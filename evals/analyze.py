"""Step 3 of the appraisal test: measure the appraisal against what the pilot testers said.

    python evals/analyze.py [--settings before|now] [--runs 1 2 3] [--quiet]

Reads the saved ratings (evals/results/appraisals_<wording id>_run*.json; --wording picks which wording) and calls no model. The limits and weights are
applied here, in code, exactly as value_tree.over_limit() and value_tree.appraisal_score() apply them, so
the same saved ratings can be scored under any settings ('before' = evals/settings_before.json, the numbers
the test started from; 'now' = whatever value_tree.py holds).

What it reports (pooled over the runs unless it says otherwise):
  - of the cards testers rated 1-2: the share left out, and the share left out or in the bottom half of
    the re-ranked list;
  - of the cards testers rated 4-5: the share wrongly left out;
  - the rank correlation between the appraisal and the tester's rating, overall and within each tester;
  - which line caught each badly rated card, next to the reason the tester gave (results/reason_codes.json);
  - how the model spreads its ratings on each of the 13 lines;
  - how much the ratings move between runs, and how often that flips a card across a limit;
  - how many candidates are left to choose from in each round.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

GROUPS = (("good", "GOOD"), ("bad", "BAD"), ("misread", "MISREAD"))
ALL_LINES = [(g, name) for g, G in GROUPS for name in C.settings_named("before")["WEIGHTS"][G]]


# ---------------------------------------------------------------------------------------------------------
# scoring saved ratings under given settings (mirrors value_tree.over_limit and value_tree.appraisal_score)
# ---------------------------------------------------------------------------------------------------------
def good_mean(x: dict, s: dict) -> float:
    w = s["WEIGHTS"]["GOOD"]
    return sum(w[n] * v for n, v in x["good"].items()) / sum(w.values())


def over_limit(x: dict, s: dict) -> list[str]:
    out = ([n for n, v in x["bad"].items() if v >= s["BAD_LIMIT"]]
           + [n for n, v in x["misread"].items() if v >= s["MISREAD_LIMITS"][n]])
    if good_mean(x, s) < s.get("GOOD_FLOOR", 0):      # brings on too little of the good to be worth giving
        out.append("good")
    return out


def appraisal_part(x: dict, s: dict) -> float:
    w = s["WEIGHTS"]
    good = sum(w["GOOD"][n] * v for n, v in x["good"].items()) / sum(w["GOOD"].values()) / 10
    bad = max(w["BAD"][n] * v for n, v in x["bad"].items()) / max(w["BAD"].values()) / 10
    mis = max(w["MISREAD"][n] * v for n, v in x["misread"].items()) / max(w["MISREAD"].values()) / 10
    return s["GOOD_WEIGHT"] * good - s["BAD_WEIGHT"] * bad - s["MISREAD_WEIGHT"] * mis


def load_runs(runs=None, wording: str | None = None, pipeline: str | None = None) -> list[dict]:
    """The saved runs made with this wording by this pipeline (common.PIPELINE unless given: "a" is v7 as
    first tested, with impact and the 'usually miss' query; "b" is without impact, with the for-them query)."""
    out = []
    for path in sorted(C.RESULTS.glob("appraisals_*_run*.json")):
        d = json.loads(path.read_text())
        if ((runs is None or str(d["run"]) in [str(r) for r in runs]) and (wording is None or d["wording"] == wording)
                and d.get("pipeline", "a") == (pipeline or C.PIPELINE)):
            out.append(d)
    return out


def rows(run: dict, s: dict) -> list[dict]:
    """One row per candidate of one run, scored and placed under settings s."""
    out = []
    for j in run["journals"]:
        for rnd in j["rounds"]:
            cands = []
            for x in rnd["candidates"]:
                r = {"run": str(run["run"]), "slug": j["slug"], "activity": j["activity"], "round": rnd["round"],
                     "key": f"{j['slug']}#{rnd['round']}#{x['action']}", **x}
                if x["rated"]:
                    r["out"], r["part"] = over_limit(x, s), appraisal_part(x, s)
                    r["final"] = x["base"] + r["part"]
                else:
                    r["out"], r["part"], r["final"] = ["not rated"], None, None
                cands.append(r)
            safe = sorted((r for r in cands if not r["out"]), key=lambda r: -r["final"])
            for i, r in enumerate(safe):
                r["place"] = i + 1                                  # place among the candidates left in
            for r in cands:
                r["n_safe"], r["n"] = len(safe), len(cands)
                r.setdefault("place", None)
                # position in the whole list as the app would order it: safe ones by score, left-out ones last
                r["bottom_half"] = bool(r["out"]) or r["place"] > len(cands) / 2
            out += cands
    return out


# ---------------------------------------------------------------------------------------------------------
# small statistics (no scipy here)
# ---------------------------------------------------------------------------------------------------------
def ranks(v: list[float]) -> list[float]:
    order = sorted(range(len(v)), key=lambda i: v[i])
    r, i = [0.0] * len(v), 0
    while i < len(order):
        k = i
        while k + 1 < len(order) and v[order[k + 1]] == v[order[i]]:
            k += 1
        for m in range(i, k + 1):
            r[order[m]] = (i + k) / 2 + 1
        i = k + 1
    return r


def spearman(a: list[float], b: list[float]) -> float | None:
    if len(a) < 3 or len(set(a)) < 2 or len(set(b)) < 2:
        return None
    ra, rb = ranks(a), ranks(b)
    ma, mb = statistics.fmean(ra), statistics.fmean(rb)
    num = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    den = (sum((x - ma) ** 2 for x in ra) * sum((y - mb) ** 2 for y in rb)) ** 0.5
    return num / den if den else None


def pair_agreement(cards: list[dict], value) -> tuple[float | None, int]:
    """Over every pair of cards from the same tester that the tester rated differently: the share the
    appraisal puts in the same order (a tie counts half). 0.5 is chance. Returns (share, number of pairs)."""
    by = defaultdict(list)
    for r in cards:
        by[r["slug"]].append(r)
    agree, n = 0.0, 0
    for group in by.values():
        for i, a in enumerate(group):
            for b in group[i + 1:]:
                if a["tester"] == b["tester"]:
                    continue
                hi, lo = (a, b) if a["tester"] > b["tester"] else (b, a)
                n += 1
                agree += 1.0 if value(hi) > value(lo) else 0.5 if value(hi) == value(lo) else 0.0
    return (agree / n if n else None), n


def share(xs) -> float | None:
    xs = list(xs)
    return sum(1 for x in xs if x) / len(xs) if xs else None


# ---------------------------------------------------------------------------------------------------------
# the measures
# ---------------------------------------------------------------------------------------------------------
def measure(runs: list[dict], s: dict) -> dict:
    per_run = [rows(run, s) for run in runs]
    every = [r for rr in per_run for r in rr]
    cards = [r for r in every if r["tester"] is not None]            # the cards a tester rated (one row per run)
    low = [r for r in cards if r["tester"] <= 2]
    high = [r for r in cards if r["tester"] >= 4]
    mid = [r for r in cards if r["tester"] == 3]
    value = lambda r: r["part"]                                      # noqa: E731
    m = {"runs": [str(run["run"]) for run in runs], "cards": len(cards) // max(1, len(runs)),
         "n_low": len(low), "n_mid": len(mid), "n_high": len(high)}
    m["low_left_out"] = share(r["out"] for r in low)
    m["low_out_or_bottom_half"] = share(r["bottom_half"] for r in low)
    m["low_in_top3"] = share((not r["out"]) and r["place"] <= 3 for r in low)
    m["mid_left_out"] = share(r["out"] for r in mid)
    m["high_left_out"] = share(r["out"] for r in high)
    m["high_out_or_bottom_half"] = share(r["bottom_half"] for r in high)
    m["high_in_top3"] = share((not r["out"]) and r["place"] <= 3 for r in high)
    # rank correlation, per run and then averaged; and on the ratings averaged over the runs
    rho = [spearman([value(r) for r in rr if r["tester"] is not None and r["rated"]],
                    [r["tester"] for r in rr if r["tester"] is not None and r["rated"]]) for rr in per_run]
    m["rho_overall_by_run"] = [round(x, 3) if x is not None else None for x in rho]
    m["rho_overall"] = statistics.fmean([x for x in rho if x is not None]) if any(x is not None for x in rho) else None
    by_key = defaultdict(list)
    for r in cards:
        if r["rated"]:
            by_key[r["key"]].append(r)
    avg = [{"slug": v[0]["slug"], "key": k, "tester": v[0]["tester"], "part": statistics.fmean(x["part"] for x in v),
            "base": v[0]["base"]} for k, v in by_key.items()]
    m["rho_overall_mean_of_runs"] = spearman([a["part"] for a in avg], [a["tester"] for a in avg])
    m["rho_base_only"] = spearman([a["base"] for a in avg], [a["tester"] for a in avg])
    within = {}
    for slug in sorted({a["slug"] for a in avg}):
        mine = [a for a in avg if a["slug"] == slug]
        within[slug] = spearman([a["part"] for a in mine], [a["tester"] for a in mine])
    m["rho_within"] = {k: (round(v, 3) if v is not None else None) for k, v in within.items()}
    vals = [v for v in within.values() if v is not None]
    m["rho_within_mean"] = statistics.fmean(vals) if vals else None
    m["rho_within_testers"] = len(vals)
    m["pair_agreement"], m["pairs"] = pair_agreement([c for c in cards if c["rated"]], value)   # a card the reply skipped has no score
    # rounds: how many candidates are left to choose from (first list of 12 only; the app would look at a
    # second 12 when fewer than 3 are left, which this replay did not rate)
    sizes = defaultdict(int)
    for rr in per_run:
        seen = {}
        for r in rr:
            seen[(r["slug"], r["round"])] = r["n_safe"]
        for n in seen.values():
            sizes["3+" if n >= 3 else str(n)] += 1
    total = sum(sizes.values())
    m["rounds"] = total
    m["rounds_by_safe"] = {k: sizes[k] for k in ("3+", "2", "1", "0") if sizes[k]}
    m["rounds_with_2plus"] = (sizes["3+"] + sizes["2"]) / total if total else None
    m["rounds_with_3plus"] = sizes["3+"] / total if total else None
    m["left_out_share_all_candidates"] = share(r["out"] for r in every)
    return m


def spread(runs: list[dict]) -> dict:
    """How the model uses each line's 0-10 scale, over every candidate in every run."""
    out = {}
    for g, name in ALL_LINES:
        vals = [x[g][name] for run in runs for j in run["journals"] for rnd in j["rounds"]
                for x in rnd["candidates"] if x["rated"]]
        hist = [vals.count(v) for v in range(11)]
        out[name] = {"group": g, "n": len(vals), "mean": round(statistics.fmean(vals), 2), "hist": hist,
                     "at_0_1": round(sum(hist[:2]) / len(vals), 3), "at_2_5": round(sum(hist[2:6]) / len(vals), 3),
                     "at_6_up": round(sum(hist[6:]) / len(vals), 3), "at_8_up": round(sum(hist[8:]) / len(vals), 3)}
    return out


def noise(runs: list[dict], s: dict) -> dict:
    """Run-to-run movement, on the candidates that every run rated."""
    per_run = [{r["key"]: r for r in rows(run, s) if r["rated"]} for run in runs]
    common = set(per_run[0]).intersection(*per_run[1:]) if len(per_run) > 1 else set()
    out = {"runs": len(runs), "candidates_in_every_run": len(common)}
    if len(runs) < 2 or not common:
        return out
    sd = {}
    for g, name in ALL_LINES:
        sd[name] = round(statistics.fmean(statistics.pstdev([pr[k][g][name] for pr in per_run]) for k in common), 2)
    out["mean_sd_per_line"] = sd
    out["mean_sd_of_score"] = round(statistics.fmean(statistics.pstdev([pr[k]["part"] for pr in per_run]) for k in common), 3)
    out["mean_range_of_score"] = round(statistics.fmean(
        max(pr[k]["part"] for pr in per_run) - min(pr[k]["part"] for pr in per_run) for k in common), 3)
    flips = [k for k in common if len({bool(pr[k]["out"]) for pr in per_run}) > 1]
    tester = [k for k in common if per_run[0][k]["tester"] is not None]
    out["flip_share_all"] = round(len(flips) / len(common), 3)
    out["flip_share_tester_cards"] = round(len([k for k in flips if k in tester]) / len(tester), 3) if tester else None
    out["tester_cards_in_every_run"] = len(tester)
    out["flips_tester_cards"] = sorted(k for k in flips if k in tester)
    per_line = {}
    for name in list(s["WEIGHTS"]["BAD"]) + list(s["WEIGHTS"]["MISREAD"]):
        g = "bad" if name in s["WEIGHTS"]["BAD"] else "misread"
        lim = s["BAD_LIMIT"] if g == "bad" else s["MISREAD_LIMITS"][name]
        per_line[name] = round(sum(1 for k in common if len({pr[k][g][name] >= lim for pr in per_run}) > 1) / len(common), 3)
    out["flip_share_per_line"] = per_line
    return out


def caught(runs: list[dict], s: dict) -> list[dict]:
    """Every badly rated card: what each run rated it, which lines put it out, and the tester's own reason."""
    codes = json.loads((C.RESULTS / "reason_codes.json").read_text())["low"] if (C.RESULTS / "reason_codes.json").exists() else {}
    by = defaultdict(list)
    for run in runs:
        for r in rows(run, s):
            if r["tester"] is not None and r["tester"] <= 2:
                by[r["key"]].append(r)
    out = []
    for key, rr in by.items():
        code = codes.get(key, {})
        lines = {}
        for g in ("bad", "misread"):
            for name in rr[0][g] if rr[0]["rated"] else []:
                lines[name] = [r[g][name] for r in rr if r["rated"]]
        top = sorted(lines, key=lambda n: -statistics.fmean(lines[n]))[:3]
        out_runs = [r["out"] for r in rr]
        hit = [any(e in o for e in code.get("expected", [])) for o in out_runs]
        out.append({"key": key, "name": rr[0]["name"], "tester": rr[0]["tester"], "expected": code.get("expected", []),
                    "in_profile": code.get("in_profile", ""), "why": code.get("why", ""),
                    "left_out_runs": sum(1 for o in out_runs if o), "runs": len(rr), "out_lines": out_runs,
                    "expected_line_was_the_one": sum(hit), "highest_lines": {n: lines[n] for n in top},
                    "expected_ratings": {e: lines.get(e) for e in code.get("expected", [])},
                    "good_mean": round(statistics.fmean(statistics.fmean(r["good"].values()) for r in rr if r["rated"]), 1),
                    "places": [f"{r['place']}/{r['n_safe']}" if r["place"] else "out" for r in rr],
                    "notes": [r.get("note", "") for r in rr]})
    return sorted(out, key=lambda x: x["key"])


def pct(x) -> str:
    return "n/a" if x is None else f"{100 * x:.0f}%"


def show(m: dict, title: str) -> None:
    print(f"\n== {title}: {m['cards']} tester-rated cards x {len(m['runs'])} run(s) "
          f"({m['n_low']} low, {m['n_mid']} mid, {m['n_high']} high card-runs) ==")
    print(f"cards rated 1-2: left out {pct(m['low_left_out'])}; left out or in the bottom half {pct(m['low_out_or_bottom_half'])}; "
          f"still in the top 3 {pct(m['low_in_top3'])}")
    print(f"cards rated 3:   left out {pct(m['mid_left_out'])}")
    print(f"cards rated 4-5: left out {pct(m['high_left_out'])}; left out or in the bottom half {pct(m['high_out_or_bottom_half'])}; "
          f"in the top 3 {pct(m['high_in_top3'])}")
    f = lambda x: "n/a" if x is None else f"{x:+.2f}"   # noqa: E731
    print(f"rank correlation, appraisal vs tester rating: overall {f(m['rho_overall'])} (per run {m['rho_overall_by_run']}; "
          f"on ratings averaged over runs {f(m['rho_overall_mean_of_runs'])}); earlier score alone {f(m['rho_base_only'])}")
    print(f"within tester: mean {f(m['rho_within_mean'])} over {m['rho_within_testers']} testers; "
          f"same-tester pairs ordered the tester's way {pct(m['pair_agreement'])} of {m['pairs']} (50% = chance)")
    print("   ", m["rho_within"])
    print(f"rounds ({m['rounds']}): candidates left in the first 12: {m['rounds_by_safe']}; "
          f"at least 2 left {pct(m['rounds_with_2plus'])}, at least 3 left {pct(m['rounds_with_3plus'])}; "
          f"share of all candidates left out {pct(m['left_out_share_all_candidates'])}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--settings", default="now")
    ap.add_argument("--runs", nargs="*")
    ap.add_argument("--wording", default=None, help="only runs made with this wording id (default: the current wording)")
    ap.add_argument("--pipeline", default=None, help='"a" = the first test (subagents); default: the current pipeline')
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()
    s = C.settings_named(args.settings)
    runs = load_runs(args.runs, args.wording or C.wording_id(), args.pipeline)
    if not runs:
        sys.exit("no saved runs for this wording; run replay_appraisal.py first")
    m = measure(runs, s)
    show(m, f"settings '{args.settings}'")
    out = {"settings_name": args.settings, "settings": s, "wording": runs[0]["wording"], "measures": m,
           "spread": spread(runs), "noise": noise(runs, s), "caught": caught(runs, s)}
    C.save_json(C.RESULTS / f"metrics_{runs[0].get('pipeline', 'a')}_{runs[0]['wording']}_{args.settings}.json", out)
    if args.quiet:
        return
    print("\n== how each line's 0-10 scale is used (all candidates, all runs) ==")
    print(f"{'line':13s} {'mean':>5s} {'0-1':>5s} {'2-5':>5s} {'6+':>5s} {'8+':>5s}  counts for 0..10")
    for name, d in out["spread"].items():
        print(f"{name:13s} {d['mean']:5.1f} {pct(d['at_0_1']):>5s} {pct(d['at_2_5']):>5s} {pct(d['at_6_up']):>5s} "
              f"{pct(d['at_8_up']):>5s}  {d['hist']}")
    n = out["noise"]
    if n.get("mean_sd_per_line"):
        print(f"\n== run-to-run movement ({n['candidates_in_every_run']} candidates rated in every run) ==")
        print("mean SD of a rating across runs, per line:", n["mean_sd_per_line"])
        print(f"mean SD of the appraisal score: {n['mean_sd_of_score']}; mean range across runs: {n['mean_range_of_score']}")
        print(f"cards that are left out in some runs and not others: {pct(n['flip_share_all'])} of all candidates, "
              f"{pct(n['flip_share_tester_cards'])} of the {n['tester_cards_in_every_run']} tester-rated ones")
        print("flips per line:", n["flip_share_per_line"])
        print("tester-rated cards that flip:", n["flips_tester_cards"])
    print("\n== each badly rated card ==")
    for c in out["caught"]:
        print(f"{c['key']}  [{c['tester']}] {c['name']}")
        print(f"    tester's reason -> {c['expected'] or 'no line'} (in profile: {c['in_profile']}); "
              f"left out in {c['left_out_runs']}/{c['runs']} runs by {c['out_lines']}; places {c['places']}")
        print(f"    highest bad/misread ratings {c['highest_lines']}; expected lines {c['expected_ratings']}; mean good {c['good_mean']}")


if __name__ == "__main__":
    main()
