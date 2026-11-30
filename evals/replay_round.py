"""Replay the whole first round with v7's code, next to what v6 gave on 11/13.

    python evals/replay_round.py --label api --backend api --run api1 [--settings now|before] [--wording now|before]

For each of the 16 pilot journals, value_tree.plan_round() is run from the stored tree (as it stood when
round 1 was planned) and the fresh profile of the given run (the same intake and update replies as
replay_appraisal.py used, so no new profile is drawn). plan_round() asks v7's "for this person" query itself,
so what comes back is what v7 would really give this person first. The things v6's profile update had added
to the tree as things to try are taken off first (common.drop_v6_proposals), because v7 no longer adds them.

--settings picks the limits and weights and --wording the appraisal's wording: 'before' is how both stood
when the first test began (evals/settings_before.json, evals/wording_before.json), 'now' is value_tree.py as
it is. A reply is found by its prompt, so a second label reuses every reply whose prompt did not change, and
only what the new settings really change is asked again.

Output: evals/results/round1_<label>.json (everything) and round1_<label>.md (v6's cards with what the
tester said, then v7's candidates and cards, journal by journal, for reading side by side).
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

vt = C.vt


def replay(backend, j: dict, profiles: dict | None = None) -> dict:
    C.tag(j["slug"])
    profile = profiles[j["slug"]] if profiles else C.fresh_profile(backend, j)[0]
    w = C.at_round(j, profile, 1)
    dropped = C.drop_v6_proposals(w["tree"])
    C.tag(f"{j['slug']}#r1")
    rnd = vt.plan_round(backend, w)
    tree, old = w["tree"], j["rounds"][0]
    name = lambda aid: (tree["actions"].get(aid) or j["tree"]["actions"][aid])["name"]   # noqa: E731
    return {
        "slug": j["slug"], "activity": j["activity"], "answer": j["answer"], "qa": j["qa"],
        "profile_text": vt.profile_text(w),
        "dropped_v6_proposals": dropped,
        "for_them": [{"action": aid, "name": tree["actions"][aid]["name"], "what": tree["actions"][aid]["what"],
                      "answers": tree["actions"][aid].get("answers", ""),
                      "new": tree["actions"][aid].get("source") == "for them"} for aid in w.get("last_for_them_ids", [])],
        "v6": [{"action": c["action"], "name": name(c["action"]), "what": j["tree"]["actions"][c["action"]]["what"],
                "rating": C.rating_of(c), "helps": (c.get("review") or {}).get("helps", ""),
                "instead": (c.get("review") or {}).get("instead", "")} for c in old["cards"]],
        "deeper": (old.get("review") or {}).get("deeper", ""), "other": (old.get("review") or {}).get("other", ""),
        "later_rounds": [{"round": r["number"], "deeper": (r.get("review") or {}).get("deeper", ""),
                          "other": (r.get("review") or {}).get("other", ""),
                          "cards": [{"action": c["action"], "name": name(c["action"]), "rating": C.rating_of(c),
                                     "helps": (c.get("review") or {}).get("helps", ""),
                                     "instead": (c.get("review") or {}).get("instead", "")} for c in r["cards"]]}
                         for r in j["rounds"][1:]],
        "appraised": [{**e, "name": name(e["action"]), "what": tree["actions"][e["action"]]["what"],
                       "source": tree["actions"][e["action"]].get("source", "tree")} for e in rnd["appraised"]],
        "v7": [{"action": c["action"], "name": name(c["action"]), "what": tree["actions"][c["action"]]["what"],
                "source": tree["actions"][c["action"]].get("source", "tree"),
                "answers": tree["actions"][c["action"]].get("answers", ""),
                "wanted": c["action"] in w.get("last_for_them_ids", []),
                "why_chosen": c["why_chosen"], "moment": c["moment"], "appraisal": c["appraisal"],
                "care": vt.care_note(c["appraisal"], j["activity"]), "card": c["card"]} for c in rnd["cards"]],
    }


def as_markdown(done: list[dict], label: str, settings: dict) -> str:
    out = [f"# Round 1, v6 (11/13) next to v7 ({label})", "",
           f"Settings: {settings}", ""]
    for d in done:
        v6_ids, v7_ids = [c["action"] for c in d["v6"]], [c["action"] for c in d["v7"]]
        out += [f"## {d['activity']} ({d['slug']})", "", f"First answer: {d['answer']}", ""]
        out += [f"- Q: {x['q']} A: {x['a']}" for x in d["qa"]]
        out += ["", "Profile v7 held:", "", d["profile_text"], "", "**v6 gave:**", ""]
        for c in d["v6"]:
            kept = " (v7 gives it too)" if c["action"] in v7_ids else ""
            out.append(f"- [{c['action']}] {c['name']}: tester rated {c['rating']}{kept}. Helps: {c['helps'] or '-'} | "
                       f"Instead: {c['instead'] or '-'}")
        out += ["", f"Tester, deeper: {d['deeper'] or '-'}", f"Tester, other: {d['other'] or '-'}", ""]
        for r in d["later_rounds"]:
            if r["deeper"] or r["other"] or any(c["rating"] for c in r["cards"]):
                out.append(f"Round {r['round']} (v6): " + "; ".join(
                    f"{c['name']} [{c['rating']}]" for c in r["cards"]) + f" | deeper: {r['deeper'] or '-'} | other: {r['other'] or '-'}")
        out += ["", "**What v7's for-them query proposed** (added to the tree as candidates):", ""]
        out += [f"- [{x['action']}] {x['name']}{'' if x['new'] else ' (already on the tree)'}: {x['what']} "
                f"(answers: {x['answers']})" for x in d["for_them"]]
        if d["dropped_v6_proposals"]:
            out += ["", "Taken off the tree (v6's update had added them as things to try): " + "; ".join(d["dropped_v6_proposals"])]
        out += ["", "**v7's candidates** (best first by the earlier score; ratings good / bad / misread):", ""]
        for e in d["appraised"]:
            if "good" not in e:
                out.append(f"- [{e['action']}] {e['name']}: not rated, left out")
                continue
            rate = lambda g: " ".join(f"{k[:4]}{v}" for k, v in e[g].items())   # noqa: E731
            flag = f" **LEFT OUT: {', '.join(e['left_out'])}**" if e["left_out"] else ""
            mark = (" <- v6 card" if e["action"] in v6_ids else "") + (" (for them)" if e.get("source") == "for them" else "")
            out.append(f"- [{e['action']}] {e['name']} (base {e['base']}, score {e['score']}){flag}{mark}: "
                       f"{rate('good')} / {rate('bad')} / {rate('misread')}. {e.get('note', '')}")
        out += ["", "**v7 gives:**", ""]
        for c in d["v7"]:
            new = ("" if c["action"] in v6_ids else " (new)") + (" (for them)" if c.get("source") == "for them" else "")
            card = c["card"]
            out.append(f"- [{c['action']}] {c['name']}{new}: {c['what']} Chosen because: {c['why_chosen']}")
            out.append(f"  - Card: {card.get('title', '')} | key: {card.get('key', '')} | enough: {card.get('enough', '')}")
            out.append(f"  - Why (card): {' '.join(vt.as_list(card.get('why')))}")
            if c["care"]:
                out.append(f"  - Care note passed to the writer: {c['care'].strip()}")
        if not d["v7"]:
            out.append("- (no cards: nothing safe was left)")
        out.append("")
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True)
    ap.add_argument("--settings", default="now")
    ap.add_argument("--backend", default="queue", choices=["queue", "api", "mock"])
    ap.add_argument("--run", default="1")
    ap.add_argument("--wording", default="now", choices=["now", "before"])
    ap.add_argument("--cap", type=float, default=9.5, help="stop calling the API once the ledger reaches this many dollars")
    ap.add_argument("--only", nargs="*", default=None, help="only journals whose slug contains one of these")
    ap.add_argument("--profile-from", default=None, help="use the profiles this finished run drew, and ask no intake or update")
    args = ap.parse_args()
    profiles = C.saved_profiles(args.profile_from) if args.profile_from else None
    journals = [j for j in C.pilot_journals() if not args.only or any(o in j["slug"] for o in args.only)]
    settings = C.settings_named(args.settings)
    C.use_settings(settings)
    C.use_wording(args.wording)
    backend = C.make_backend(args.backend, f"run{args.run}" if args.backend == "queue" else args.run, args.cap)
    done, waiting = C.run_all(lambda j: replay(backend, j, profiles), journals, 8 if args.backend == "api" else 1)
    vt._pool.shutdown(wait=True)        # card calls run in threads: let them all queue their prompts
    if args.backend == "api":
        backend.report()
    if waiting:
        print(f"{len(done)} journals done, {waiting} waiting for replies")
        backend.report()
        return
    C.save_json(C.RESULTS / f"round1_{args.label}.json",
                {"label": args.label, "settings": settings, "wording": C.wording_id(), "pipeline": C.PIPELINE,
                 "journals": done})
    (C.RESULTS / f"round1_{args.label}.md").write_text(as_markdown(done, args.label, settings))
    same = sum(len({c["action"] for c in d["v6"]} & {c["action"] for c in d["v7"]}) for d in done)
    sizes = [len(d["v7"]) for d in done]
    mine = sum(1 for d in done for c in d["v7"] if c["wanted"])
    print(f"wrote evals/results/round1_{args.label}.json and .md: {len(done)} journals; v7 round sizes {sizes}; "
          f"{same} of {sum(len(d['v6']) for d in done)} v6 cards are given again; {mine} of {sum(sizes)} cards came "
          f"from the for-them query")


if __name__ == "__main__":
    main()
