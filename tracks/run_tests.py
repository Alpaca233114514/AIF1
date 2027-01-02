"""Run each test file in its own process, several at a time. Same tests as unittest discover."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import subprocess
import sys
from time import monotonic

ROOT = Path(__file__).resolve().parent


def run(path):
    start = monotonic()
    done = subprocess.run([sys.executable,"-X","utf8","-m","unittest","discover","-s",str(ROOT),"-p",path.name,"-v"],
                          cwd=ROOT.parent,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                          encoding="utf-8",errors="replace")
    return path.name,done.returncode,done.stdout,monotonic()-start


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers",type=int,default=os.cpu_count() or 1)
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers must be positive")
    # 大文件先跑，避免最后只剩一个长任务。 Start the largest files first.
    files = sorted(ROOT.glob("test_*.py"),key=lambda p:-p.stat().st_size)
    total,failed = 0,[]
    with ThreadPoolExecutor(args.workers) as pool:
        for name,code,output,seconds in pool.map(run,files):
            count = re.search(r"^Ran (\d+) tests?",output,re.M)
            total += int(count[1]) if count else 0
            print(output,f"== {name} {seconds:.1f} s\n",sep="",flush=True)
            # 没有跑到测试也算失败。 A file that ran nothing must not pass silently.
            if code or not count or not int(count[1]):
                failed.append(name)
    print(f"Ran {total} tests in {len(files)} files")
    if failed:
        sys.exit("FAILED: "+", ".join(failed))
    print("OK")


if __name__ == "__main__":
    main()
