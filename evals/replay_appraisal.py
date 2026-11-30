"""Replay v7's appraisal on the cards the pilot testers actually saw.

    python evals/replay_appraisal.py --run api1 --backend api [--profile-run api1] [--cap 9.5]
    python evals/replay_appraisal.py --run 1                      (--backend queue: subagents answer prompt files)

For each of the 16 pilot journals:
  1. v7's intake is run again on the stored first answer and follow-up answers, then v7's profile update,
     giving the profile v7 would hold when round 1 is planned (common.fresh_profile).
  2. For every round with a rated card (round 1 if the tester rated nothing), the stored tree is put back to
     how it stood when that round was planned. v7's own "for this person" query is asked, its answers go on
     the tree, and the principles are scored from that, as plan_round() does. The candidates are the 12 that
     v7 then ranks first. A card the tester rated that isn't among them takes the place of the lowest-ranked
     one nobody rated, so the model always rates a realistic list of 12 that holds every rated card.
  3. value_tree.appraise() is called on that list, and every rating is saved with the tester's rating.

Output: evals/results/appraisals_<wording id>_run<run>.json (the wording id changes whenever the appraisal's
wording does, so ratings made with different wording are never mixed). Run it three times under three run
names to see how much the ratings move between runs; --profile-run makes a run reuse another run's intake,
update and for-them replies, so that only the appraisal is drawn again. Everything after this reads the
saved files and calls no model.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

vt = C.vt


def candidates_for(w: dict, rnd: dict, ranked: list[tuple[str, float]]) -> list[dict]:
    """The 12 candidates for this round, best first by the earlier score, with the rated cards forced in."""
    need = dict(ranked)
    every = vt.ranked_actions(w, ranked)
    rank = {aid: i + 1 for i, (aid, _, _) in enumerate(every)}
    cands = [{"action": aid, "principle": pid, "base": round(base, 3), "rank": rank[aid], "forced": False}
             for aid, pid, base in every[:vt.CANDIDATES]]
    shown = {x["action"] for x in rnd["cards"] if C.rating_of(x) is not None}
    for c in rnd["cards"]:
        if C.rating_of(c) is None or c["action"] in [x["action"] for x in cands]:
            continue
        found = next(((pid, base) for aid, pid, base in every if aid == c["action"]), None)
        pid, base = found or (c["principle"], vt.action_score(w, c["action"], need.get(c["principle"], 0.0)))
        drop = next((x for x in reversed(cands) if x["action"] not in shown), None)
        if drop is not None and len(cands) >= vt.CANDIDATES:
            cands.remove(drop)
        cands.append({"action": c["action"], "principle": pid, "base": round(base, 3),
                      "rank": rank.get(c["action"]), "forced": True})   # rank None = v7 holds it out of reach
    cands.sort(key=lambda x: -x["base"])
    return cands


def replay(backend, j: dict, profiles: dict | None = None) -> dict:
    C.tag(j["slug"])
    if profiles:        # hold the profile of an earlier run fixed (no intake or update is asked)
        profile, changed = profiles[j["slug"]], {"done": [], "partial": []}
    else:
        profile, changed = C.fresh_profile(backend, j)
    out = {"slug": j["slug"], "activity": j["activity"], "v6_level": j["profile"]["level"], "profile": profile,
           "update_done": changed["done"], "update_partial": changed["partial"], "rounds": []}
    waiting = None
    for rnd in C.rated_rounds(j):
        w = C.at_round(j, profile, rnd["number"])
        C.drop_v6_proposals(w["tree"])    # v7's tree would not hold them; a rated one is still forced in below
        out.setdefault("profile_text", vt.profile_text(w))
        C.tag(f"{j['slug']}#r{rnd['number']}")
        try:
            asked = vt.for_them_prompt(w)
            got = vt.ask_for_them(backend, asked)
            ranked = vt.score_principles(w, vt.take_for_them(w, got))
            cands = candidates_for(w, rnd, ranked)
            rated = vt.appraise(backend, w, [(x["action"], x["principle"]) for x in cands])
        except C.Pending as e:
            waiting = e
            continue
        tester = {c["action"]: C.rating_of(c) for c in rnd["cards"]}
        for x in cands:
            a = w["tree"]["actions"][x["action"]]
            x.update(name=a["name"], what=a["what"], overall=a["overall"], principle_level=a["principle"],
                     state=a["state"], source=a.get("source", "tree"), answers=a.get("answers", ""),
                     wanted=x["action"] in w.get("last_for_them_ids", []),      # the for-them query named it
                     shown=x["action"] in tester, tester=tester.get(x["action"]),
                     rated=x["action"] in rated, **(rated.get(x["action"]) or {}))
        call = w["calls"][-1]
        row = {"round": rnd["number"], "candidates": cands, "prompt": call["prompt"], "raw": call["raw"],
               "for_them": [{"action": aid, "name": w["tree"]["actions"][aid]["name"],
                             "new": w["tree"]["actions"][aid].get("source") == "for them",
                             "answers": w["tree"]["actions"][aid].get("answers", "")} for aid in w.get("last_for_them_ids", [])]}
        if hasattr(backend, "record"):
            row["call"] = backend.record(call["prompt"], "appraise")          # seconds, tokens, dollars
            row["for_them_call"] = backend.record(asked, "for them")
        out["rounds"].append(row)
    if waiting:
        raise waiting
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--backend", default="queue", choices=["queue", "api", "mock"])
    ap.add_argument("--profile-run", default=None, help="reuse this run's intake, update and for-them replies (api only)")
    ap.add_argument("--cap", type=float, default=9.5, help="stop calling the API once the ledger reaches this many dollars")
    ap.add_argument("--only", default="", help="only journals whose slug contains this (for a first, small trial)")
    ap.add_argument("--profile-from", default=None, help="use the profiles this finished run drew, and ask no intake or update")
    args = ap.parse_args()
    profiles = C.saved_profiles(args.profile_from) if args.profile_from else None
    backend = C.make_backend(args.backend, f"run{args.run}" if args.backend == "queue" else args.run, args.cap, args.profile_run)
    journals = [j for j in C.pilot_journals() if args.only in j["slug"]]
    done, waiting = C.run_all(lambda j: replay(backend, j, profiles), journals, 8 if args.backend == "api" else 1)
    if args.backend == "api":
        backend.report()
    if waiting:
        print(f"{len(done)} journals done, {waiting} waiting for replies")
        backend.report()
        return
    if args.only:
        print(f"trial on {len(done)} journal(s) only; nothing saved")
        return
    out = {"run": args.run, "backend": args.backend, "model": getattr(backend, "model", ""), "pipeline": C.PIPELINE,
           "wording": C.wording_id(), "journals": done}
    path = C.RESULTS / f"appraisals_{C.wording_id()}_run{args.run}.json"
    C.save_json(path, out)
    cands = [x for jj in done for r in jj["rounds"] for x in r["candidates"]]
    print(f"wrote {path.relative_to(C.ROOT)}: {len(done)} journals, {sum(len(jj['rounds']) for jj in done)} rounds, "
          f"{len(cands)} candidates ({sum(1 for x in cands if x['tester'] is not None)} rated by a tester, "
          f"{sum(1 for x in cands if x['forced'])} of those forced in; {sum(1 for x in cands if x['source'] == 'for them')} "
          f"from the for-them query); {sum(1 for x in cands if not x['rated'])} the reply left unrated")


if __name__ == "__main__":
    main()
