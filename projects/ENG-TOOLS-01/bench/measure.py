"""Benchmark one route in a fresh process, then within one interpreter.

Usage: python bench/measure.py reference 5
       python bench/measure.py toolkit 5
No machine name or local path is written to the evidence.
"""

import argparse
import json
import platform
import statistics
import subprocess
import sys
from pathlib import Path
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[1]
TASKS = ("buck", "mosfet", "pins", "board")


def process(args):
    start = perf_counter_ns()
    p = subprocess.run(
        [sys.executable, "-B", *args], cwd=ROOT, capture_output=True, check=True
    )
    duration = round((perf_counter_ns() - start) / 1e6, 6)
    return duration, json.loads(p.stdout)


def measure(tool, route, count):
    if route == "reference":
        cmd = ["bench/reference.py", tool, "--repeats", "0"]
        warm = ["bench/reference.py", tool, "--repeats", str(count)]
    else:
        cmd = ["eng.py", "run", f"examples/{tool}.json"]
        if tool == "board":
            cmd.extend(["--netlist", "examples/board.xml"])
        warm = ["bench/measure.py", "_worker", str(count), "--tool", tool]
    runs = []
    original = None
    for _ in range(count + 1):
        duration, record = process(cmd)
        answer = record["answer"] if route == "reference" else record
        if original is not None and original != answer:
            raise RuntimeError(f"{tool}: nondeterministic process output")
        original = answer
        runs.append(duration)
    _, loop = process(warm)
    if loop["answer"] != original:
        raise RuntimeError(f"{tool}: API and CLI disagree")
    if route == "toolkit":
        del loop["answer"]  # examples/expected/ contains the CLI answer
    return {
        "argv_after_python_B": cmd,
        "first_process_ms": runs[0],
        "repeat_process_ms": runs[1:],
        "repeat_process_median_ms": statistics.median(runs[1:]),
        "in_process": loop,
    }


def worker(task, count):
    # Delay importing the local runtime until the first call, like reference.py.
    sys.path.insert(0, str(ROOT))
    from reference import sample

    def run():
        from engtools import evaluate

        extra = (ROOT / "examples/board.xml").read_bytes() if task == "board" else None
        return evaluate((ROOT / f"examples/{task}.json").read_bytes(), extra)

    return sample(run, count + 1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("route", choices=("reference", "toolkit", "_worker"))
    parser.add_argument("repeats", type=int, choices=range(1, 101))
    parser.add_argument("--tool", choices=TASKS)
    args = parser.parse_args()
    if args.route == "_worker":
        if not args.tool:
            parser.error("worker needs --tool")
        result = worker(args.tool, args.repeats)
    else:
        result = {
            "route": args.route,
            "os": platform.system(),
            "os_release": platform.release(),
            "arch": platform.machine(),
            "python": platform.python_version(),
            "clock": "perf_counter_ns",
            "repeats": args.repeats,
            "human_ms": None,
            "review_ms": None,
            "samples": {
                t: measure(t, args.route, args.repeats)
                for t in TASKS
                if not args.tool or t == args.tool
            },
        }
    print(json.dumps(result, ensure_ascii=True, indent=2, allow_nan=False))
