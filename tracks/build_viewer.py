"""Build an offline viewer from fresh local races or a supplied replay directory."""
import argparse
from datetime import datetime
from pathlib import Path
import subprocess

from game import ROOT, FIRST_SEASON
from gp_probe import run


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--hd", action="store_true", help="build the high-detail circuit viewer")
    parser.add_argument("--replays", type=Path, help="directory containing 回放/*.json.gz")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    project = ROOT.parent
    folder = project / "circuit-hd" if args.hd else ROOT
    output = args.output or (folder / "AIF1-Circuits.html" if args.hd else project / "AIF1-Tracks-12L.html")
    if output.exists():
        parser.error(f"{output} 已存在，请用 --output 指定新文件名")
    if not (project / "node_modules/three/package.json").is_file():
        parser.error("请先运行 npm ci --ignore-scripts")
    if not all((project / "models" / name).is_file() for name in
               ("04-gemini.glb", "06-gpt.glb", "03-claude.glb")):
        subprocess.run(["node", "test.mjs", "--build"], cwd=project, check=True)
    base = args.replays
    if base is None:
        demo = project / "tmp" / datetime.now().strftime("viewer-%Y%m%d-%H%M%S-%f")
        base = demo / "short"
        print(f"回放目录 {base}", flush=True)
        run(demo, ["short"], FIRST_SEASON, 2, showcase=True)
    if not (base / "回放").is_dir():
        parser.error(f"找不到 {base / '回放'}")
    subprocess.run(["node", folder / "pack.mjs", base.resolve(), output.resolve()], cwd=project, check=True)


if __name__ == "__main__":
    main()
