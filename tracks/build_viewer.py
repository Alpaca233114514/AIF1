"""Build an offline viewer from fresh local races or a supplied replay directory."""
import argparse
from datetime import datetime
from pathlib import Path
import subprocess

from game import ROOT, FIRST_SEASON, IDS
from gp_probe import run


def main():
    parser = argparse.ArgumentParser()
    quality = parser.add_mutually_exclusive_group()
    quality.add_argument("--standard",action="store_true",help="build the legacy four-circuit page")
    quality.add_argument("--hd", action="store_true", help="build the high-detail circuit viewer")
    quality.add_argument("--uhd", action="store_true", help="build the ten-circuit UHD viewer")
    quality.add_argument("--fuhd", action="store_true", help="build the ten-circuit FUHD viewer")
    parser.add_argument("--replays", type=Path, help="directory containing 回放/*.json.gz")
    parser.add_argument("--output", type=Path)
    for number in ("08","09"):
        parser.add_argument("--s01-"+number, metavar="DRIVER", help="assign s01 model to this replay driver")
    parser.add_argument("--workers",type=int,choices=range(1,5),default=1,help="concurrent demo races")
    args = parser.parse_args()
    args.uhd = not (args.hd or args.standard)
    project = ROOT.parent
    folder = project / "circuit-hd" if args.hd or args.uhd else ROOT
    default = project / "AIF1-UHD.html" if args.uhd else (
        folder / "AIF1-Circuits.html" if args.hd else project / "AIF1-Tracks-12L.html")
    output = args.output or (project / "AIF1-FUHD.html" if args.fuhd else default)
    if output.exists():
        parser.error(f"{output} 已存在，请用 --output 指定新文件名")
    if not all((project / "node_modules" / package / "package.json").is_file() for package in ("three","mediabunny","meshoptimizer")):
        parser.error("请先运行 npm ci --ignore-scripts")
    if not all((project / "models" / name).is_file() for name in
               ("04-gemini.glb", "06-gpt.glb", "03-claude.glb")):
        subprocess.run(["node", "test.mjs", "--build"], cwd=project, check=True)
    base = args.replays
    if base is None:
        demo = project / "tmp" / datetime.now().strftime("viewer-%Y%m%d-%H%M%S-%f")
        base = demo / "short"
        print(f"回放目录 {base}", flush=True)
        run(demo, ["short"], FIRST_SEASON if args.standard else IDS, showcase=True,workers=args.workers)
    if not (base / "回放").is_dir():
        parser.error(f"找不到 {base / '回放'}")
    command = ["node", folder / "pack.mjs", base.resolve(), output.resolve()]
    if args.uhd:
        command.append("--fuhd" if args.fuhd else "--uhd")
    for number in ("08","09"):
        driver = getattr(args, "s01_"+number)
        if driver:
            command.extend(["--s01-"+number, driver])
    subprocess.run(command, cwd=project, check=True)


if __name__ == "__main__":
    main()
