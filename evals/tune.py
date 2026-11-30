"""Step 5 of the appraisal test: look for better limits and weights, using only the saved ratings.

    python evals/tune.py one      # one setting at a time, from the starting numbers: what each change does
    python evals/tune.py search   # a grid over all of them, judged with one tester held out at a time

No model is called. Both read the saved ratings made with the current wording (evals/results/appraisals_*_run*.json).

`one` changes a single number, leaves the rest as value_tree.py has them (TUNE_BASE=before starts instead
from evals/settings_before.json, the numbers the first test began with) and
prints the measures for each run separately as well as pooled, so a gain can be compared with how much the
same measure moves from run to run. A change is only worth making when its gain is clearly outside that.

`search` is the guard against fitting 16 people: for each tester in turn, the best settings are picked on
the other testers only and then scored on the one left out. The held-out scores, added up over all testers,
are what to quote. It also prints how often each value was the pick, which shows whether the data really
prefers a value (picked every time) or cannot tell (picks scattered).

What "best" means, in the order the brief gives:
  (a) cards rated 1-2 are left out or land in the bottom half      (higher is better)
  (b) cards rated 4-5 are almost never left out                    (a cap: see HIGH_OUT_CAP)
  (c) same-tester pairs are ordered the way the tester rated them  (higher is better)
  (d) rounds still have at least 3 candidates to choose from       (higher is better)
The bad lines always keep a hard limit (BAD_LIMIT is never searched above 8), and the taxonomy cases listed
in results/reason_codes.json under taxonomy_vs_tester are scored as the taxonomy has them, not as the
tester rated them: a card listed there with a rating of 4-5 is taken out of (b) and (c), so no setting is
rewarded for letting it through. Cards listed there with a rating of 3 were never part of (a) or (b).
"""
from __future__ import annotations

import copy
import itertools
import os
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import analyze as A  # noqa: E402

HIGH_OUT_CAP = 0.06       # (b): at most this share of the well-rated card-runs may be left out
TIE = 0.03                # two settings closer than this on (a) are treated as equal, and (c) then (d) decide

GRID = {
    "BAD_LIMIT": [4, 5, 6, 7, 8],
    "known": [6, 7, 8, 9],
    "beyond": [6, 7, 8, 9],
    "against": [4, 5, 6, 7, 8],
    "GOOD_WEIGHT": [0.5, 1.0, 2.0],
    "BAD_WEIGHT": [1.0, 1.5, 2.0, 3.0],
    "MISREAD_WEIGHT": [0.5, 1.0, 2.0, 3.0],
    "known_beyond_weight": [1.0, 2.0],    # the weight of 'known' and 'beyond' next to 'against' (which stays 2)
    "GOOD_FLOOR": [0, 2.5],               # leave out a candidate whose mean good rating is under this (0 = no floor)
}


def make(base: dict, **change) -> dict:
    s = copy.deepcopy(base)
    for k, v in change.items():
        if k in ("known", "beyond", "against"):
            s["MISREAD_LIMITS"][k] = v
        elif k == "known_beyond_weight":
            s["WEIGHTS"]["MISREAD"]["known"] = s["WEIGHTS"]["MISREAD"]["beyond"] = v
        elif k.startswith("w_"):                       # w_<group>_<line>, e.g. w_GOOD_competence
            _, group, line = k.split("_", 2)
            s["WEIGHTS"][group][line] = v
        else:
            s[k] = v
    return s


def taxonomy_cases() -> set[str]:
    path = C.RESULTS / "reason_codes.json"
    if not path.exists():
        return set()
    return {k for k, v in json.loads(path.read_text())["taxonomy_vs_tester"].items() if v["rating"] >= 4}


def stats(runs: list[dict], s: dict, skip: set[str]) -> dict[str, Counter]:
    """Per tester (journal): the counts every measure is built from, pooled over the runs."""
    out: dict[str, Counter] = defaultdict(Counter)
    for run in runs:
        rr = A.rows(run, s)
        rounds = {}
        for r in rr:
            rounds[(r["slug"], r["round"])] = r["n_safe"]
        for (slug, _), n in rounds.items():
            out[slug]["rounds"] += 1
            out[slug]["rounds3"] += n >= 3
            out[slug]["rounds2"] += n >= 2
        cards = [r for r in rr if r["tester"] is not None]
        for r in cards:
            c = out[r["slug"]]
            if r["tester"] <= 2:
                c["low"] += 1
                c["low_out"] += bool(r["out"])
                c["low_handled"] += r["bottom_half"]
            elif r["tester"] >= 4 and r["key"] not in skip:
                c["high"] += 1
                c["high_out"] += bool(r["out"])
        by = defaultdict(list)
        for r in cards:
            if r["rated"] and not (r["tester"] >= 4 and r["key"] in skip):
                by[r["slug"]].append(r)
        for slug, group in by.items():
            for i, a in enumerate(group):
                for b in group[i + 1:]:
                    if a["tester"] != b["tester"]:
                        hi, lo = (a, b) if a["tester"] > b["tester"] else (b, a)
                        out[slug]["pairs"] += 1
                        out[slug]["agree2"] += 2 if hi["part"] > lo["part"] else 1 if hi["part"] == lo["part"] else 0
    return out


def total(per: dict[str, Counter], leave: str | None = None, only: str | None = None) -> Counter:
    t = Counter()
    for slug, c in per.items():
        if (leave is None or slug != leave) and (only is None or slug == only):
            t.update(c)
    return t


def measures(t: Counter) -> dict:
    d = lambda a, b: (t[a] / t[b]) if t[b] else None   # noqa: E731
    return {"a_low_handled": d("low_handled", "low"), "low_left_out": d("low_out", "low"),
            "b_high_left_out": d("high_out", "high"), "c_pairs": (t["agree2"] / 2 / t["pairs"]) if t["pairs"] else None,
            "d_rounds3": d("rounds3", "rounds"), "rounds2": d("rounds2", "rounds")}


def better(m: dict, best: dict | None) -> bool:
    """The order of aims: (b) is a cap, then (a), then (c), then (d)."""
    if best is None:
        return True
    ok, best_ok = (m["b_high_left_out"] or 0) <= HIGH_OUT_CAP, (best["b_high_left_out"] or 0) <= HIGH_OUT_CAP
    if ok != best_ok:
        return ok
    if not ok and m["b_high_left_out"] != best["b_high_left_out"]:
        return m["b_high_left_out"] < best["b_high_left_out"]
    for key in ("a_low_handled", "c_pairs", "d_rounds3"):
        a, b = m[key] or 0, best[key] or 0
        if abs(a - b) > (TIE if key != "d_rounds3" else 0):
            return a > b
    return False


def fmt(m: dict) -> str:
    p = lambda x: " n/a" if x is None else f"{100 * x:3.0f}%"   # noqa: E731
    return (f"low handled {p(m['a_low_handled'])} (left out {p(m['low_left_out'])}) | high left out {p(m['b_high_left_out'])} | "
            f"pairs {p(m['c_pairs'])} | rounds with 3+ {p(m['d_rounds3'])}, 2+ {p(m['rounds2'])}")


def one(runs: list[dict], base: dict, skip: set[str]) -> None:
    print("starting numbers:      ", fmt(measures(total(stats(runs, base, skip)))))
    for run in runs:
        print(f"   run {run['run']} alone:       ", fmt(measures(total(stats([run], base, skip)))))
    extra = {f"w_GOOD_{n}": [0.0, 2.0] for n in base["WEIGHTS"]["GOOD"]}
    for name, values in {**GRID, **extra}.items():
        print(f"\n{name}")
        for v in values:
            s = make(base, **{name: v})
            mark = "  <- start" if s == base else ""
            per_run = [measures(total(stats([run], s, skip))) for run in runs]
            spread = lambda k: "/".join("n/a" if m[k] is None else f"{100 * m[k]:.0f}" for m in per_run)   # noqa: E731
            print(f"  {v!s:>5}: {fmt(measures(total(stats(runs, s, skip))))}{mark}")
            print(f"         per run: low handled {spread('a_low_handled')}, high left out {spread('b_high_left_out')}, "
                  f"pairs {spread('c_pairs')}, rounds 3+ {spread('d_rounds3')}")


def fast_stats(runs: list[dict], skip: set[str]):
    """The same counts as stats(), for the settings GRID covers, without rebuilding every row each time
    (the grid has tens of thousands of settings). Checked against stats() in search()."""
    people = []                    # one entry per (run, tester): the rounds of that tester in that run
    for run in runs:
        for j in run["journals"]:
            rounds = []
            for rnd in j["rounds"]:
                rounds.append([(x["base"], sum(1.0 * v for v in x["good"].values()) / 5.0 / 10, max(x["bad"].values()),
                                x["misread"]["known"], x["misread"]["beyond"], x["misread"]["against"], x["tester"],
                                f"{j['slug']}#{rnd['round']}#{x['action']}" in skip) if x["rated"] else
                               (None, None, None, None, None, None, x["tester"],      # the reply skipped it: left out
                                f"{j['slug']}#{rnd['round']}#{x['action']}" in skip)
                               for x in rnd["candidates"]])
            people.append((j["slug"], rounds))

    def run_one(bad_limit, known, beyond, against, gw, bw, mw, kbw, floor=0):
        out: dict[str, Counter] = defaultdict(Counter)
        for slug, rounds in people:
          c, every_card = out[slug], []
          for cands in rounds:
            safe, cards = [], []
            for base_, good, bad, k, b, a, tester, skipped in cands:
                if base_ is None:
                    if tester is not None:
                        cards.append((tester, True, None, None, skipped))
                    continue
                left = bad >= bad_limit or k >= known or b >= beyond or a >= against or good * 10 < floor
                part = gw * good - bw * (bad / 1.0 / 10) - mw * (max(kbw * k, kbw * b, 2.0 * a) / max(kbw, 2.0) / 10)
                if not left:
                    safe.append(base_ + part)
                if tester is not None:
                    cards.append((tester, left, base_ + part, part, skipped))
            safe.sort(reverse=True)
            c["rounds"] += 1
            c["rounds3"] += len(safe) >= 3
            c["rounds2"] += len(safe) >= 2
            for tester, left, final, part, skipped in cards:
                if tester <= 2:
                    c["low"] += 1
                    c["low_out"] += left
                    c["low_handled"] += left or (safe.index(final) + 1) > len(cands) / 2
                elif tester >= 4 and not skipped:
                    c["high"] += 1
                    c["high_out"] += left
            every_card += cards
          use = [x for x in every_card if x[3] is not None and not (x[0] >= 4 and x[4])]
          for i, x in enumerate(use):
              for y in use[i + 1:]:
                  if x[0] != y[0]:
                      hi, lo = (x, y) if x[0] > y[0] else (y, x)
                      c["pairs"] += 1
                      c["agree2"] += 2 if hi[3] > lo[3] else 1 if hi[3] == lo[3] else 0
        return out
    return run_one


def search(runs: list[dict], base: dict, skip: set[str]) -> None:
    names = list(GRID)
    combos = list(itertools.product(*(GRID[n] for n in names)))
    print(f"{len(combos)} settings; scoring each on the saved ratings ...", flush=True)
    run_one = fast_stats(runs, skip)
    for combo in (combos[0], combos[len(combos) // 3], combos[-1]):      # the fast path must agree with the plain one
        slow, fast = stats(runs, make(base, **dict(zip(names, combo))), skip), run_one(*combo)
        assert {k: dict(v) for k, v in slow.items()} == {k: dict(v) for k, v in fast.items()}, combo
    table = [run_one(*combo) for combo in combos]
    testers = sorted({slug for per in table[:1] for slug, c in per.items() if c["low"] + c["high"]})
    held, picks = Counter(), []
    for t in testers:
        best_i, best_m = None, None
        for i, per in enumerate(table):
            m = measures(total(per, leave=t))
            if better(m, best_m):
                best_i, best_m = i, m
        picks.append(combos[best_i])
        held.update(total(table[best_i], only=t))
    before = stats(runs, base, skip)
    rated_only = lambda per: Counter({k: v for slug in testers for k, v in per[slug].items()}) if False else total(   # noqa: E731
        {slug: per[slug] for slug in testers})
    print("\nleave one tester out, the", len(testers), "testers who rated cards:")
    print("  starting numbers:           ", fmt(measures(rated_only(before))))
    print("  picked without the tester:  ", fmt(measures(held)))
    print("\nhow often each value was the pick (out of", len(testers), "):")
    for k, n in enumerate(names):
        print(f"  {n:20s}", dict(sorted(Counter(p[k] for p in picks).items())))
    best_i, best_m = None, None
    for i, per in enumerate(table):
        m = measures(total(per))
        if better(m, best_m):
            best_i, best_m = i, m
    print("\nbest on everyone (fitted, so optimistic):", dict(zip(names, combos[best_i])))
    print("  ", fmt(best_m))
    C.save_json(C.RESULTS / "tune_search.json", {
        "grid": GRID, "testers": testers, "picks": [dict(zip(names, p)) for p in picks],
        "held_out": measures(held), "before": measures(rated_only(before)),
        "best_fitted": dict(zip(names, combos[best_i])), "best_fitted_measures": best_m})


def main() -> None:
    mode = sys.argv[1] if len(sys.argv) > 1 else "one"
    runs = A.load_runs(None, C.wording_id())
    if not runs:
        sys.exit("no saved runs for the current wording")
    base, skip = C.settings_named(os.getenv("TUNE_BASE", "now")), taxonomy_cases()   # what each change is measured from
    print(f"{len(runs)} runs; {len(skip)} well-rated cards set aside as taxonomy cases: {sorted(skip)}")
    if mode == "one":
        one(runs, base, skip)
    elif mode == "search":
        search(runs, base, skip)
    elif mode == "check":                     # tune.py check KEY=VALUE ... : one hand-picked setting, held-out style
        change = {}
        for arg in sys.argv[2:]:
            k, v = arg.split("=")
            change[k] = float(v) if "." in v else int(v)
        for label, s in (("starting numbers", base), (f"with {change}", make(base, **change)),
                         ("value_tree.py now", C.settings_named("now"))):
            print(f"{label:28s}", fmt(measures(total(stats(runs, s, skip)))))


if __name__ == "__main__":
    main()
