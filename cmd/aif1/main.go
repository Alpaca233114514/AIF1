// AIF1 constructor client. Python owns the physics and the season ledger.
package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"math"
	"os"
	"os/exec"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
)

const usage = `AIF1 造车 CLI · JSON on stdout, JSON errors on stderr
aif1 schema | status
aif1 rank games | spec | me | test | submit | status | board | opponents | matches | replay | test-replay | logs
  运行 aif1 rank --help 查看 Meow 参数。加 --local 使用本机裁判。
aif1 ladder register --team NAME [--driver PATH] [--track ID]
aif1 ladder next | board | history | audit
aif1 ladder revoke --race ID --team NAME --turn TICK --note REASON
aif1 ladder run | watch [--count N] [--new-only]
aif1 ladder cup --name NAME [--count N] [--sealed]
  天梯命令支持 --db FILE。history / audit 可用 --name 查赛季。watch 每分钟调度。
aif1 edit | preview | test | search | build | tune | advance [options]
  --team NAME             车队名称，省略时使用本地默认账本
  --in FILE|-             读设计 JSON，默认已登记赛车或 Astra
  --preset astra|swift|apex
  --set PART.KEY=NUMBER   修改参数，可重复。车名用 --set car_name=NAME
  --track ID|all          默认当前分站或上海。all 用于季前 search
  --weekend               连跑排位与热车正赛，消耗 2 次测试
  --reserve KJ            试车手为正赛预留的电量，0..800
  --grid KEY=V1,V2,...    search 枚举维度，可重复。支持 reserve
  --rank qualifying|race|total  越小越好，默认 qualifying
  --dry-run               search 只返回组合数与所需额度
  --best                  search 只输出最快候选的设计 JSON，方便传给 --in -
  --revision N            仅在车队版本匹配时操作
  --db FILE               指定独立的本地赛季账本
edit 只输出完整设计，preview 输出性能和报价。test/search 计次但不登记。
build 制造或升级，tune 仅保存免费调校。advance 进入下一站并封存当前分站。
示例  aif1 search --team nova --grid rear_wing.angle=18,24,30 --grid reserve=0,800 --weekend --rank race`

type obj = map[string]any
type flags []string

func (f *flags) String() string     { return strings.Join(*f, " ") }
func (f *flags) Set(v string) error { *f = append(*f, v); return nil }

type engine struct{ root, team, db string }

func (e engine) invoke(message obj) (obj, error) {
	message["team"] = e.team
	message["db"] = e.db
	data, err := json.Marshal(message)
	if err != nil {
		return nil, err
	}
	proc := exec.Command("python", "-X", "utf8", filepath.Join(e.root, "tracks", "workshop.py"))
	proc.Stdin = bytes.NewReader(data)
	stdout, err := proc.Output()
	if err != nil {
		return nil, fmt.Errorf("本地 Python 裁判启动失败，请检查 Python 3.10+ 与项目路径 (%w)", err)
	}
	var out obj
	if err = json.Unmarshal(stdout, &out); err != nil {
		return nil, err
	}
	if reason, ok := out["error"]; ok {
		return nil, fmt.Errorf("%v", reason)
	}
	return out, nil
}

func rootDir() (string, error) {
	exe, _ := os.Executable()
	for _, dir := range []string{filepath.Dir(exe), "."} {
		if info, err := os.Stat(filepath.Join(dir, "tracks", "workshop.py")); err == nil && info.Mode().IsRegular() {
			return dir, nil
		}
	}
	return "", errors.New("请在项目根目录运行，或将 aif1 与 tracks 放在同一目录")
}

func readDesign(input string) (obj, error) {
	var r io.Reader = os.Stdin
	if input != "-" {
		f, err := os.Open(input)
		if err != nil {
			return nil, err
		}
		defer f.Close()
		r = f
	}
	b, err := io.ReadAll(io.LimitReader(r, 16385))
	if err != nil {
		return nil, err
	}
	if len(b) > 16384 {
		return nil, errors.New("设计稿超过 16 KiB")
	}
	var d obj
	if err = json.Unmarshal(bytes.TrimPrefix(b, []byte{239, 187, 191}), &d); err != nil {
		return nil, err
	}
	if d == nil {
		return nil, errors.New("需要 JSON 对象")
	}
	return d, nil
}

type candidate struct {
	Design  obj `json:"design"`
	Reserve int `json:"reserve"`
}

func (c candidate) change(key, value string) (candidate, error) {
	if key == "reserve" {
		n, err := strconv.Atoi(value)
		if err != nil || n < 0 || n > 800 {
			return c, errors.New("reserve 允许 0..800 kJ")
		}
		c.Reserve = n
		return c, nil
	}
	// 只复制有变化的部件，让每个候选独立。 Copy on write isolates grid siblings.
	d := obj{}
	for k, v := range c.Design {
		d[k] = v
	}
	if key == "car_name" {
		d[key] = value
		c.Design = d
		return c, nil
	}
	part, field, ok := strings.Cut(key, ".")
	group, found := d[part].(obj)
	n, err := strconv.ParseFloat(value, 64)
	if !ok || !found || err != nil || math.IsInf(n, 0) || math.IsNaN(n) {
		return c, fmt.Errorf("无效参数 %s=%s", key, value)
	}
	next := obj{}
	for k, v := range group {
		next[k] = v
	}
	next[field] = n
	d[part] = next
	c.Design = d
	return c, nil
}

func expand(base candidate, sets, grid flags) ([]candidate, error) {
	result := []candidate{base}
	used := map[string]bool{}
	for i, arg := range append(sets, grid...) {
		k, v, ok := strings.Cut(arg, "=")
		if !ok || used[k] {
			return nil, fmt.Errorf("需要唯一的 KEY=VALUE，收到 %s", arg)
		}
		used[k] = true
		values := []string{v}
		if i >= len(sets) {
			values = strings.Split(v, ",")
		}
		if len(values)*len(result) > 100 {
			return nil, errors.New("组合超过 100 项")
		}
		next := []candidate{}
		seen := map[string]bool{}
		for _, parent := range result {
			for _, value := range values {
				child, err := parent.change(k, strings.TrimSpace(value))
				if err != nil {
					return nil, err
				}
				token, _ := json.Marshal(child)
				if !seen[string(token)] {
					next = append(next, child)
					seen[string(token)] = true
				}
			}
		}
		result = next
	}
	return result, nil
}

func score(lap obj, rank string) float64 {
	q, ok := lap["finish"].(float64)
	if !ok {
		return math.Inf(1)
	}
	if rank == "qualifying" {
		return q
	}
	r, ok := lap["race"].(obj)["finish"].(float64)
	if !ok {
		return math.Inf(1)
	}
	if rank == "race" {
		return r
	}
	return q + r
}

func run(args []string) (any, error) {
	command := args[0]
	fs := flag.NewFlagSet(command, flag.ContinueOnError)
	fs.SetOutput(io.Discard)
	team := fs.String("team", "AIF1", "")
	db := fs.String("db", "", "")
	input := fs.String("in", "", "")
	preset := fs.String("preset", "", "")
	track := fs.String("track", "", "")
	weekend := fs.Bool("weekend", false, "")
	reserve := fs.Int("reserve", 0, "")
	rank := fs.String("rank", "qualifying", "")
	dry := fs.Bool("dry-run", false, "")
	best := fs.Bool("best", false, "")
	revision := fs.Int("revision", -1, "")
	var sets, grid flags
	fs.Var(&sets, "set", "")
	fs.Var(&grid, "grid", "")
	if err := fs.Parse(args[1:]); err != nil {
		return nil, err
	}
	if fs.NArg() > 0 {
		return nil, fmt.Errorf("意外参数 %s", fs.Arg(0))
	}
	common := " team db revision "
	allowed := map[string]string{"schema": "", "status": common, "advance": common}
	for _, name := range []string{"edit", "preview", "test", "search", "build", "tune"} {
		allowed[name] = common + "in preset set "
	}
	allowed["test"] += "track weekend reserve "
	allowed["search"] += "track weekend reserve grid rank dry-run best "
	opts, ok := allowed[command]
	if !ok {
		return nil, errors.New("未知命令，运行 aif1 --help")
	}
	var bad string
	fs.Visit(func(f *flag.Flag) {
		if !strings.Contains(opts, " "+f.Name+" ") {
			bad = f.Name
		}
	})
	if bad != "" {
		return nil, fmt.Errorf("%s 不接受 --%s", command, bad)
	}
	if *best && *dry {
		return nil, errors.New("--best 与 --dry-run 不能同时使用")
	}
	for _, assignment := range sets {
		if strings.HasPrefix(assignment, "reserve=") {
			return nil, errors.New("留电策略请用 --reserve")
		}
	}
	if *revision < -1 {
		return nil, errors.New("revision 不能小于 -1")
	}
	if *reserve < 0 || *reserve > 800 {
		return nil, errors.New("reserve 允许 0..800 kJ")
	}
	if *rank != "qualifying" && (!*weekend || (*rank != "race" && *rank != "total")) {
		return nil, errors.New("race 或 total 需要 --weekend")
	}
	if command == "search" && len(grid) == 0 {
		return nil, errors.New("search 需要至少一个 --grid")
	}
	root, err := rootDir()
	if err != nil {
		return nil, err
	}
	e := engine{root, *team, *db}
	if command == "schema" {
		return e.invoke(obj{"schema": true})
	}
	if *preset != "" {
		if *input != "" || (*preset != "astra" && *preset != "swift" && *preset != "apex") {
			return nil, errors.New("请单独指定有效的 --preset")
		}
		*input = filepath.Join(root, "tracks", "designs", *preset+".json")
	}
	// 管道上游可能刚扣完测试额度。 Read upstream data before taking the revision snapshot.
	var inputDesign obj
	if *input != "" {
		inputDesign, err = readDesign(*input)
		if err != nil {
			return nil, err
		}
	}
	meta, err := e.invoke(obj{"jobs": []obj{{"action": "preview"}}})
	if err != nil {
		return nil, err
	}
	state := meta["state"].(obj)
	rev := int(state["revision"].(float64))
	if *revision != -1 && rev != *revision {
		return nil, errors.New("车队版本已变化，请先读取 status")
	}
	if command == "status" {
		return state, nil
	}
	design := meta["answers"].([]any)[0].(obj)["design"].(obj)
	if inputDesign != nil {
		design = inputDesign
	}
	candidates, err := expand(candidate{design, *reserve}, sets, grid)
	if err != nil {
		return nil, err
	}
	phase := int(state["phase"].(float64))
	var tracks []string
	for _, id := range state["calendar"].([]any) {
		tracks = append(tracks, id.(string))
	}
	if *track == "" {
		*track = tracks[0]
		if phase > 0 && phase <= len(tracks) {
			*track = tracks[phase-1]
		}
	}
	if (command == "search" || command == "test") && phase > 0 && (phase > len(tracks) || tracks[phase-1] != *track) {
		return nil, errors.New("仅可在未封存的当前分站试车")
	}
	if *track == "all" {
		if phase != 0 || command != "search" {
			return nil, errors.New("--track all 仅限季前 search")
		}
	} else {
		tracks = []string{*track}
	}
	action := command
	if action == "edit" || *dry {
		action = "preview"
	}
	if action == "search" {
		action = "test"
	}
	if *weekend && !*dry {
		action = "weekend"
	}
	jobs := []obj{}
	for _, c := range candidates {
		for _, id := range tracks {
			jobs = append(jobs, obj{"action": action, "design": c.Design, "track": id, "reserve": c.Reserve})
		}
	}
	required := len(jobs)
	if *weekend {
		required *= 2
	}
	if *dry {
		// 干跑只校验每种设计一次。 Validate each design once, without charging laps.
		jobs = nil
		for _, c := range candidates {
			jobs = append(jobs, obj{"action": "preview", "design": c.Design, "track": tracks[0]})
		}
	}
	reply, err := e.invoke(obj{"revision": rev, "jobs": jobs})
	if err != nil {
		return nil, err
	}
	answers := reply["answers"].([]any)
	updated := reply["state"].(obj)
	first := answers[0].(obj)
	if *dry {
		return obj{"combinations": len(candidates), "tracks": tracks, "required": required, "available": state["tests"]}, nil
	}
	switch command {
	case "edit":
		return first["design"], nil
	case "advance":
		return updated, nil
	case "search":
		rows := []obj{}
		for i, c := range candidates {
			j := i * len(tracks)
			laps := []obj{}
			total := 0.
			for _, a := range answers[j : j+len(tracks)] {
				lap := a.(obj)["result"].(obj)
				laps = append(laps, lap)
				total += score(lap, *rank)
			}
			a := answers[j].(obj)
			row := obj{"design": a["design"], "quote": a["quote"], "reserve": c.Reserve, "laps": laps, "mean_s": nil}
			if !math.IsInf(total, 1) {
				row["mean_s"] = total / float64(len(tracks))
			}
			rows = append(rows, row)
		}
		sort.SliceStable(rows, func(i, j int) bool {
			a, ok := rows[i]["mean_s"].(float64)
			b, valid := rows[j]["mean_s"].(float64)
			return ok && (!valid || a < b)
		})
		if *best {
			if rows[0]["mean_s"] == nil {
				return nil, errors.New("候选均未完赛，测试已计次")
			}
			return rows[0]["design"], nil
		}
		return obj{"rank": *rank, "used": required, "remaining": updated["tests"], "revision": updated["revision"], "candidates": rows}, nil
	}
	first["state"] = updated
	return first, nil
}

func main() {
	args := os.Args[1:]
	if len(args) > 0 && (args[0] == "ladder" || args[0] == "rank") {
		root, err := rootDir()
		if err == nil {
			script := filepath.Join(root, "tracks", "ladder.py")
			if args[0] == "rank" {
				script = filepath.Join(root, "rank_cli.py")
			}
			cmd := exec.Command("python", append([]string{"-X", "utf8", script}, args[1:]...)...)
			cmd.Stdout, cmd.Stderr = os.Stdout, os.Stderr
			err = cmd.Run()
		}
		if err != nil {
			if exit, ok := err.(*exec.ExitError); ok {
				os.Exit(exit.ExitCode())
			}
			json.NewEncoder(os.Stderr).Encode(obj{"error": err.Error()})
			os.Exit(2)
		}
		return
	}
	if len(args) == 0 || args[0] == "help" || args[len(args)-1] == "--help" || args[len(args)-1] == "-h" {
		fmt.Println(usage)
		return
	}
	out, err := run(args)
	if err != nil {
		json.NewEncoder(os.Stderr).Encode(obj{"error": err.Error()})
		os.Exit(2)
	}
	if err = json.NewEncoder(os.Stdout).Encode(out); err != nil {
		os.Exit(1)
	}
}
