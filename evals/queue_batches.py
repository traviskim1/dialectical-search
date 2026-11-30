"""Split the prompts a queue run is waiting on into lists, one per subagent.

    python evals/queue_batches.py <run> <n> [--step appraise]

Reads evals/results/queue/<run>/pending.json (written by the last pass of a replay script) and writes
batch_<stamp>_<i>.txt files in the same folder. Each line pair in a batch file is

    PROMPT <path of the prompt to read>
    REPLY  <path the reply must be written to>

Prompts are dealt out in turn after sorting by journal, so two prompts about the same person (for example
the appraisals of their round 1 and round 2) go to different subagents whenever n > 1. That matters: in the
app every prompt is its own call, and a subagent that has just rated one list should not rate a second list
for the same person.
"""
import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("run")
ap.add_argument("n", type=int)
ap.add_argument("--step", default="")
args = ap.parse_args()

folder = C.RESULTS / "queue" / args.run
pending = [p for p in json.loads((folder / "pending.json").read_text())
           if not (folder / f"{p['key']}.reply.txt").exists() and p["step"].startswith(args.step)]
pending.sort(key=lambda p: (p["tag"], p["step"]))
n = max(1, min(args.n, len(pending)))
stamp = time.strftime("%H%M%S")
for i in range(n):
    mine = pending[i::n]
    path = folder / f"batch_{stamp}_{i + 1}.txt"
    path.write_text("".join(f"PROMPT {folder / (p['key'] + '.prompt.txt')}\nREPLY  {folder / (p['key'] + '.reply.txt')}\n"
                            for p in mine))
    print(path, len(mine), "prompts:", sorted({p["step"].split(" (")[0] for p in mine}))
