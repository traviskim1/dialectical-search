"""What would v7 do if a pilot tester had answered one more follow-up question?

    python evals/what_if.py --slug <part of a slug> --qa evals/results/what_if_<name>.json --backend api

The pilot's stored answers can't show what the new "what do you want from the activity" question would
bring, because nobody was asked it. This replays one journal's first round with extra question-and-answer
pairs added to the stored ones, and prints what the for-them query proposes and how each candidate is
appraised. The extra answers are taken from what the tester wrote in their review, so the file that holds
them lives under evals/results/ with everything else derived from participants' words.
The file is a JSON list: [{"q": "...", "a": "..."}].
"""
import argparse
import copy
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import analyze as A  # noqa: E402
from replay_appraisal import replay  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--slug", required=True)
ap.add_argument("--qa", required=True)
ap.add_argument("--run", default="whatif")
ap.add_argument("--backend", default="api", choices=["queue", "api", "mock"])
ap.add_argument("--cap", type=float, default=9.5)
args = ap.parse_args()

j = copy.deepcopy(next(x for x in C.pilot_journals() if args.slug in x["slug"]))
j["qa"] = j["qa"] + json.loads(Path(args.qa).read_text())
backend = C.make_backend(args.backend, f"run{args.run}" if args.backend == "queue" else args.run, args.cap)
try:
    out = replay(backend, j)
except C.Pending:
    backend.report()
    sys.exit("waiting for replies")
if args.backend == "api":
    backend.report()
s = C.settings_named("now")
rnd = out["rounds"][0]
print("\nprofile:\n" + out["profile_text"])
print("\nthe for-them query proposed:")
for x in rnd["for_them"]:
    print(f"  - {x['name']}{'' if x['new'] else ' (already on the tree)'}  <- {x['answers']}")
rows = []
for x in rnd["candidates"]:
    if x["rated"]:
        rows.append({**x, "out": A.over_limit(x, s), "final": x["base"] + A.appraisal_part(x, s)})
print("\ncandidates, best first (left-out ones last):")
for x in sorted(rows, key=lambda r: (bool(r["out"]), -r["final"])):
    worst = max(x["bad"], key=x["bad"].get)
    mark = "for them" if x["wanted"] else f"v6 card, rated {x['tester']}" if x["tester"] is not None else "tree"
    print(f"  {'OUT ' + ','.join(x['out']) if x['out'] else 'kept':16s} good {statistics.fmean(x['good'].values()):.1f} "
          f"worst bad {worst} {x['bad'][worst]} external {x['bad']['external']} against {x['misread']['against']} | "
          f"{x['name'][:70]} ({mark})")
C.save_json(C.RESULTS / f"what_if_{args.run}_{j['slug']}.json", out)
