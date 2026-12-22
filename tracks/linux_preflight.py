"""Exercise trusted repository drivers on a Linux x86-64 runner."""
import json
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory

from workshop import PRESETS, request

ROOT = Path(__file__).resolve().parents[1]


def check(folder):
    db = folder/"ladder.db"

    def run(script,*args):
        raw = subprocess.check_output([sys.executable,"-X","utf8",script,*args],cwd=ROOT)
        return json.loads(raw)

    def rank(*args):
        return run("rank_cli.py","--local","--f1",*args)

    def ladder(action,*args):
        return run("tracks/ladder.py",action,"--db",db,*args)

    practice = rank("test","tracks/drivers/free.py","--opp","ai:aif1:feedback",
                    "--track","shanghai","-o",folder/"practice.json")
    if (practice["status"]!="done" or practice["ranked"] or practice["session"]!="FP"
            or len(practice["seats"])!=2
            or any(not row["best_ms"] or row["reason"]!="session_complete" for row in practice["seats"])):
        raise RuntimeError("practice failed")
    print("Practice",practice["seats"],flush=True)
    for team in ("free","feedback"):
        request(team,"build",PRESETS[0],db=db)
        entry = rank("submit",f"tracks/drivers/{team}.py","--team",team,"--db",db)
        probes = entry["preflight"]
        print(team,probes,flush=True)
        if (entry["state"]!="active" or [p["steps"] for p in probes]!=[160,240]
                or any(p["cpu_clock"]!="linux_process_cpu" for p in probes)):
            raise RuntimeError("missing Linux preflight")
        if team=="free" and ladder("run","--new-only")["completed"]:
            raise RuntimeError("single entrant started a race")
    result = ladder("run","--new-only")
    event, = result["events"]
    if ([s["stage"] for s in event["qualifying"]["sessions"]]!=["Q"] or event["laps"]!=12
            or {c["team"] for c in event["cars"]}!={"free","feedback"}
            or any(c["faults"] or c["q_faults"] or c["retired"] or not c["qualifying"]
                   or c["status"]!="OK" or c["completed"]!=12 for c in event["cars"])):
        raise RuntimeError(f"ranked session failed: {[(c['team'], c['status'], c['completed'], c['reason']) for c in event['cars']]}")
    print("Race",[(c["team"],c["grid"],c["status"],c["completed"]) for c in event["cars"]])
    audit = ladder("audit")
    if audit["events"]!=1 or audit["replays"]!=2 or ladder("run","--new-only")["completed"]:
        raise RuntimeError("missing replays or duplicate settlement")
    print("Audit",audit)


if __name__=="__main__":
    if sys.platform!="linux" or platform.machine()!="x86_64":
        raise SystemExit("Linux x86-64 required")
    with TemporaryDirectory() as tmp:
        check(Path(tmp))
