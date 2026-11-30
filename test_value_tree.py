"""Tests for v7 (pytest -q). They use the mock backend, so no model is needed."""

import os
import re
from pathlib import Path

import pytest

os.environ["DATABASE_URL"] = ""   # before importing value_tree: .env must never point tests at the real database

import value_tree as vt
from mock_backend import MockBackend


@pytest.fixture(autouse=True)
def tmp_journals(tmp_path, monkeypatch):
    monkeypatch.setenv("JOURNALS_DIR", str(tmp_path / "journals"))


def started():
    b = MockBackend()
    j = vt.start(b, "I'm getting into it. I already do the obvious thing.")
    assert j["questions"], "the mock asks one follow-up question"
    vt.answer_questions(b, j, ["About a month, twice a week."])
    return b, j


def give_feedback(b, j, texts, general=""):
    rnd = vt.current_round(j)
    for c in rnd["cards"]:
        c["free"] = texts.get(c["action"], "It went fine.")
    vt.ask_guided(b, j)
    for c in rnd["cards"]:
        c["guided_a"] = ["They were nearby." for _ in c["guided_q"]]
    rnd["general"] = general
    return vt.close_round(b, j)


def test_search_prompt_is_travis_wording():
    assert vt.SEARCH_PROMPT.startswith("Tell me about an activity you are interested in.")


def test_the_follow_up_questions_cover_what_they_want_from_the_activity():
    b, j = started()
    first, second = [c["prompt"] for c in j["calls"] if c["step"] == "intake"]
    assert "what they want from the activity" in first and "one question asks that" in first
    assert "one question asks that" not in second, "questions are asked once"
    assert "what they say they want from the activity" in second, "and what they answer goes into the profile"


def test_a_little_scary_is_not_a_mark_against_an_action():
    """Travis, 11/28/26: trying something that takes some nerve is a good way into new things. The appraisal
    is told so, and the fear line is about fear that makes the person pull back, with its hard limit kept."""
    b, j = started()
    prompt = next(c["prompt"] for c in j["calls"] if c["step"] == "appraise")
    assert "Being a little scary is not a mark against an action" in prompt
    assert "nerves of trying something new" in prompt
    assert vt.over_limit(appraisal(fear=vt.BAD_LIMIT)) == ["fear"] and vt.over_limit(appraisal(fear=vt.BAD_LIMIT - 1)) == []


def test_outside_reasons_count_against_an_action_even_when_asked_for():
    """The taxonomy wins over what the person asks for (Travis's rule; the pilot's training-log case): the
    for-them query is told not to feed an outside reason, and the appraisal's external line counts it."""
    b, j = started()
    asked = next(c["prompt"] for c in j["calls"] if c["step"] == "for them")
    rated = next(c["prompt"] for c in j["calls"] if c["step"] == "appraise")
    assert "is itself an outside reason" in asked and "don't feed it" in asked
    assert "even when outside reasons are what they say they want" in rated
    assert vt.over_limit(appraisal(external=vt.BAD_LIMIT)) == ["external"]


def test_tree_shape_and_shared_action():
    _, j = started()
    t = j["tree"]
    assert len(t["values"]) == 3 and len(t["principles"]) == 6
    assert len(vt.parents(t, "a1")) == 2, "a1 is listed under two principles in two values, stored once"
    assert t["principles"][vt.parents(t, "a1")[0]]["value"] != t["principles"][vt.parents(t, "a1")[1]]["value"]


def test_crossing_off_a_shared_action_counts_everywhere():
    _, j = started()
    # the intake said "already", so the mock update crossed off a1
    assert j["tree"]["actions"]["a1"]["state"] == "done"
    for pid in vt.parents(j["tree"], "a1"):
        assert vt.coverage(j, pid) > 0


def test_first_round_has_2_to_3_cards_within_reach():
    _, j = started()
    rnd = vt.current_round(j)
    assert vt.MIN_CARDS <= len(rnd["cards"]) <= vt.CARDS
    for c in rnd["cards"]:
        a = j["tree"]["actions"][c["action"]]
        assert a["state"] != "done"
        assert a["overall"] <= j["profile"]["level"] + vt.AWARENESS + vt.STRETCH
        assert c["card"]["title"]


def test_for_them_weight_shrinks_with_closed_rounds():
    b, j = started()
    w0 = vt.for_them_weight(j)
    give_feedback(b, j, {})
    assert vt.for_them_weight(j) < w0


def test_partial_counts_half():
    _, j = started()
    pid = "p6"
    for a in j["tree"]["principles"][pid]["actions"]:
        j["tree"]["actions"][a]["state"] = "open"
    first = j["tree"]["principles"][pid]["actions"][0]
    j["tree"]["actions"][first]["state"] = "partial"
    n = len(j["tree"]["principles"][pid]["actions"])
    assert vt.coverage(j, pid) == pytest.approx(vt.PARTIAL_CREDIT / n)


def test_engaged_actions_are_crossed_off_and_new_ones_suggested():
    b, j = started()
    first = [c["action"] for c in vt.current_round(j)["cards"]]
    give_feedback(b, j, {})
    for aid in first:
        assert j["tree"]["actions"][aid]["state"] == "done"
    second = [c["action"] for c in vt.current_round(j)["cards"]]
    assert not set(first) & set(second)


def test_failure_comes_back_with_a_reply():
    b, j = started()
    aid = vt.current_round(j)["cards"][0]["action"]
    give_feedback(b, j, {aid: "I was scared to try it."})
    nxt = vt.current_round(j)["cards"]
    retry = [c for c in nxt if c["action"] == aid]
    assert retry and retry[0]["retry"] and retry[0]["reply"]
    assert j["tree"]["actions"][aid]["attempts"] == 1


def test_no_chance_doesnt_count_as_an_attempt():
    b, j = started()
    aid = vt.current_round(j)["cards"][0]["action"]
    give_feedback(b, j, {aid: "It didn't come up this week."})
    assert j["tree"]["actions"][aid]["attempts"] == 0
    assert any(c["action"] == aid for c in vt.current_round(j)["cards"])


def test_backtrack_after_three_failures():
    b, j = started()
    aid = vt.current_round(j)["cards"][0]["action"]
    for k in range(vt.MAX_ATTEMPTS):
        assert any(c["action"] == aid for c in vt.current_round(j)["cards"]), f"retry {k} missing"
        summary = give_feedback(b, j, {aid: "I did the other thing instead."})
    assert summary.get("backtracked"), "third failure backtracks"
    a = j["tree"]["actions"][aid]
    assert a["blocked_by"] and not vt.available(j, aid)
    new_pid = summary["backtracked"][0]["principle"]
    assert new_pid in j["boost"]
    cards = [c["action"] for c in vt.current_round(j)["cards"]]
    assert aid not in cards
    assert set(cards) & set(a["blocked_by"]), "the easier steps come next"


def test_unrelated_things_they_noticed_are_added_to_the_tree():
    b, j = started()
    n = len(j["tree"]["actions"])
    summary = give_feedback(b, j, {}, general="I noticed something new about the people across from me.")
    assert summary["added"] and len(j["tree"]["actions"]) == n + 1
    assert j["tree"]["actions"][summary["added"][0]]["state"] == "done"


def test_misc_details_go_outside_the_tree():
    b, j = started()
    give_feedback(b, j, {}, general="I'm heavier than most people there.")
    assert "heavier build" in j["profile"]["misc"]


def test_journal_saved_and_reloads():
    b, j = started()
    again = vt.load(j["slug"])
    assert again["tree"] == j["tree"] and again["rounds"][0]["cards"]
    assert (vt.journals_dir() / j["slug"] / "tree.md").exists()
    assert j["calls"] and all("prompt" in c and "raw" in c for c in j["calls"])


def test_build_tree_drops_unknown_and_orphans():
    data = {"values": [{"name": "V", "principles": [{"name": "P", "actions": ["x1", "nope"]}]}],
            "actions": [{"id": "x1", "name": "Do it"}, {"id": "x2", "name": "Orphan"}]}
    tree, problems = vt.build_tree(data)
    assert list(tree["actions"]) == ["a1"]
    assert any("unknown" in p for p in problems) and any("dropped" in p for p in problems)


def test_level_moves_at_most_one():
    b, j = started()
    j["profile"]["level"] = 2
    orig = b.complete
    b.complete = lambda p, step="", max_tokens=0: (
        '{"done": [], "partial": [], "new_actions": [], "knowledge": [], "level": 9, "principle_levels": {}, "misc": []}'
        if step.startswith("update") else orig(p, step))
    vt.update(b, j, "anything", "test")
    assert j["profile"]["level"] == 3


ACTIVITY_WORDS = r"\b(basketball|screen|rebound|dribbl\w*|layup|shot|court|teammate|defender|guitar|chess|choir|paint\w*)\b"


def test_prompts_know_no_activity():
    prompts = [v for k, v in vars(vt).items() if k.startswith("PROMPT_") or k.endswith("_RULE")]
    prompts += [what for group in (vt.GOOD, vt.BAD, vt.MISREAD) for _, what in group.values()]
    for p in prompts:
        assert not re.search(ACTIVITY_WORDS, p, re.I), re.search(ACTIVITY_WORDS, p, re.I).group(0)


def test_there_is_no_impact_rating_anywhere():
    """Impact was taken out on 11/25/26: no prompt asks for it, no action carries it, and a tree reply
    that still gives one is read without it."""
    b, j = started()
    prompts = [v for k, v in vars(vt).items() if k.startswith("PROMPT_")] + [c["prompt"] for c in j["calls"]]
    assert not any("impact" in p.lower() for p in prompts)
    assert not hasattr(vt, "IMPACT_WEIGHT") and all("impact" not in a for a in j["tree"]["actions"].values())
    tree = j["tree"]
    pid = next(iter(tree["principles"]))
    base = {"called": "", "what": "", "why": "", "overall": j["profile"]["level"], "principle": 1}
    one = vt.new_action(tree, {**base, "name": "Rated low by an old tree", "impact": 2}, "test")
    two = vt.new_action(tree, {**base, "name": "Rated high by an old tree", "impact": 9}, "test")
    assert vt.action_score(j, one, 1.0) == vt.action_score(j, two, 1.0)


def test_an_action_one_step_above_the_person_ranks_before_one_further_off():
    _, j = started()
    tree, level = j["tree"], j["profile"]["level"] + vt.AWARENESS
    pid = next(iter(tree["principles"]))
    base = {"called": "", "what": "", "why": "", "principle": level + 1}
    near = vt.new_action(tree, {**base, "name": "One step above them", "overall": level + 1}, "test")
    far = vt.new_action(tree, {**base, "name": "Well below them", "overall": 1}, "test")
    vt.attach(tree, near, pid)
    vt.attach(tree, far, pid)
    order = [a for a, _ in vt.shortlist(j, [(pid, 1.0)])]
    assert order.index(near) < order.index(far)


def test_what_is_worth_this_persons_trying_goes_on_the_tree():
    b, j = started()
    tree = j["tree"]
    new = [aid for aid, a in tree["actions"].items() if a["source"] == "for them"]
    assert len(new) == 1, "the answer that points at an action the tree already has is not added a second time"
    assert tree["actions"]["a8"]["answers"] and tree["actions"]["a8"]["source"] == "tree"
    a = tree["actions"][new[0]]
    assert vt.parents(tree, new[0]) == ["p5"] and a["answers"] and a["state"] == "open"
    assert vt.current_round(j)["for_them"] == ["Action 2.1.2", "A thing worth their trying"]
    assert new[0] in [e["action"] for e in vt.current_round(j)["appraised"]], "and it is appraised like any other"
    give_feedback(b, j, {})
    assert len([x for x in tree["actions"].values() if x["source"] == "for them"]) == 1, "nor on the next round"


def test_the_for_them_query_is_about_this_person_and_no_one_else():
    b, j = started()
    first = next(c for c in j["calls"] if c["step"] == "for them")["prompt"]
    assert "not about people at their level in general" in first
    assert vt.profile_text({**j, "profile": {**j["profile"], "knowledge": j["profile"]["knowledge"][:1]}}).splitlines()[0] in first
    assert all(p["name"] in first for p in j["tree"]["principles"].values())
    assert "Action 1.1.1" in first, "it sees the map, so it can point at an action there instead of writing it again"
    assert "don't give them again" not in first, "nothing has been given yet"
    give_feedback(b, j, {})
    again = [c for c in j["calls"] if c["step"] == "for them"][-1]["prompt"]
    given = j["tree"]["actions"][j["rounds"][0]["cards"][0]["action"]]["name"]
    assert "don't give them again" in again and given in again


def test_the_update_adds_only_what_they_already_do():
    b, j = started()
    import json
    import mock_backend
    before = set(j["tree"]["actions"])
    real = mock_backend.REPLIES["update"]
    mock_backend.REPLIES["update"] = lambda p: json.dumps({
        "done": [], "partial": [], "knowledge": [], "level": None, "principle_levels": {}, "misc": [],
        "new_actions": [{"name": "A thing they could try", "what": "", "why": "", "principles": ["p1"], "state": "open",
                         "overall": 2, "principle": 2},
                        {"name": "A thing they do", "what": "", "why": "", "principles": ["p1"], "state": "done",
                         "overall": 2, "principle": 2}]})
    try:
        vt.update(b, j, "anything", "test")
    finally:
        mock_backend.REPLIES["update"] = real
    added = [j["tree"]["actions"][a]["name"] for a in set(j["tree"]["actions"]) - before]
    assert added == ["A thing they do"], "what they could try next comes from the for-them query, not from here"


def test_tree_is_built_while_the_questions_are_answered():
    b = MockBackend()
    j = vt.start(b, "I'm getting into it. I already do the obvious thing.")
    assert j["questions"] and j["tree"] is None
    ahead = vt._trees[j["key"]]                      # started by start(), before any answer
    assert ahead.result()["tree"]["actions"]
    vt.answer_questions(b, j, ["About a month, twice a week."])
    assert b.calls["tree"] == 1, "the tree built ahead is used, not asked for again"
    assert j["key"] not in vt._trees
    steps = [c["step"] for c in j["calls"]]
    assert steps.count("tree") == 1 and steps.index("tree") < steps.index("update (intake)")
    # same tree, cards and prompts as when nothing is built ahead
    assert plain_run(vt.PREFETCH_TREE) == plain_run(False)


def plain_run(prefetch):
    old, vt.PREFETCH_TREE = vt.PREFETCH_TREE, prefetch
    try:
        _, j = started()
    finally:
        vt.PREFETCH_TREE = old
    return (j["tree"], [c["card"] for c in j["rounds"][0]["cards"]],
            sorted((c["step"], c["prompt"], c["raw"]) for c in j["calls"]))


def test_the_for_them_query_is_one_call_a_round_and_each_card_is_its_own_call():
    b, j = started()
    cards = vt.current_round(j)["cards"]
    assert b.calls["for them"] == 1 and "miss" not in b.calls and "locate misses" not in b.calls
    assert b.calls["expand"] == len(cards)
    steps = [c["step"] for c in j["calls"]]
    assert sorted(s for s in steps if s.startswith("expand")) == sorted(f"expand ({c['action']})" for c in cards)
    assert vt.current_round(j)["for_them"] and all(c["card"]["id"] == c["action"] for c in cards)
    give_feedback(b, j, {})
    assert b.calls["for them"] == 2 and b.calls["expand"] == len(cards) + len(vt.current_round(j)["cards"])


def test_every_card_call_is_given_every_cards_moment():
    b, j = started()
    cards = vt.current_round(j)["cards"]
    moments = [c["moment"] for c in cards]
    assert all(moments) and len(set(moments)) == len(moments), "the choose call gives each card its own moment"
    for call in (c for c in j["calls"] if c["step"].startswith("expand")):
        assert all(f"Moment: {m}" in call["prompt"] for m in moments)
    # a retried action keeps the scene it had, and the newly chosen ones are told to stay clear of it
    first = cards[0]["action"]
    give_feedback(b, j, {first: "I was scared to."})
    again = next(c for c in vt.current_round(j)["cards"] if c["action"] == first)
    assert again["retry"] and again["moment"] == "Imagine you're there."
    choose = [c for c in j["calls"] if c["step"] == "choose"][-1]
    assert "- Imagine you're there." in choose["prompt"]
    new_cards = [c for c in j["calls"] if c["step"].startswith("expand")][-len(vt.current_round(j)["cards"]):]
    assert all("Moment: Imagine you're there." in c["prompt"] for c in new_cards)


def test_the_for_them_query_reads_the_profile_from_before_the_update():
    b, j = started()
    j["profile"]["knowledge"].append("a line known before this round closed")
    real_update = vt.update

    def update_adding_a_line(backend, jj, new_text, why):
        jj["profile"]["knowledge"].append("a line the update added")
        return real_update(backend, jj, new_text, why)

    vt.update = update_adding_a_line
    try:
        give_feedback(b, j, {})
    finally:
        vt.update = real_update
    asked = [c for c in j["calls"] if c["step"] == "for them"][-1]
    assert "a line known before this round closed" in asked["prompt"]
    assert "a line the update added" not in asked["prompt"]


def test_a_card_that_fails_keeps_the_trees_write_up():
    b, j = started()
    real = b.complete
    b.complete = lambda prompt, step="", max_tokens=0: "not json" if step.startswith("expand") else real(prompt, step)
    give_feedback(b, j, {})
    for c in vt.current_round(j)["cards"]:
        assert c["card"]["id"] == c["action"] and c["card"]["title"] == j["tree"]["actions"][c["action"]]["name"]


def test_rounds_end_cleanly_when_nothing_is_left():
    b, j = started()
    for _ in range(30):
        if not vt.current_round(j)["cards"]:
            break
        give_feedback(b, j, {})
    assert vt.current_round(j)["cards"] == [], "an empty round, not an error, once nothing is within reach"


# ---- what a suggestion brings on in the person (GOOD / BAD / MISREAD) ----
def appraisal(good=5, bad=1, misread=1, **one):
    """An appraisal entry with every line at the given rating, except the lines named in `one`."""
    out = {"good": {k: good for k in vt.GOOD}, "bad": {k: bad for k in vt.BAD},
           "misread": {k: misread for k in vt.MISREAD}, "note": "test"}
    for name, v in one.items():
        next(g for g in out.values() if isinstance(g, dict) and name in g)[name] = v
    return out


def appraise_with(monkeypatch, rate):
    """Make the mock's appraise step rate each candidate id with rate(id) -> appraisal entry (or None to skip it)."""
    import json
    import mock_backend

    def reply(prompt):
        ids = mock_backend._ids(prompt.split("These are things they could be given to try", 1)[-1])
        return json.dumps({"appraised": [{"id": i, **rate(i)} for i in ids if rate(i) is not None]})
    monkeypatch.setitem(mock_backend.REPLIES, "appraise", reply)


def test_every_card_is_appraised_and_the_ratings_are_kept():
    b, j = started()
    rnd = vt.current_round(j)
    assert b.calls["appraise"] == 1
    assert rnd["appraised"] and all(set(e["good"]) == set(vt.GOOD) for e in rnd["appraised"])
    for c in rnd["cards"]:
        assert c["appraisal"]["action"] == c["action"] and c["appraisal"]["left_out"] == []
    assert vt.load(j["slug"])["rounds"][0]["cards"][0]["appraisal"]["bad"]["fear"] == 1


@pytest.mark.parametrize("line", list(vt.BAD) + list(vt.MISREAD))
def test_an_action_over_a_limit_is_never_suggested(monkeypatch, line):
    b, j = started()
    first = {c["action"] for c in vt.current_round(j)["cards"]}
    limit = vt.BAD_LIMIT if line in vt.BAD else vt.MISREAD_LIMITS[line]
    appraise_with(monkeypatch, lambda i: appraisal(good=10, **({line: limit} if i in first else {})))
    j2 = vt.start(b, "I'm getting into it. I already do the obvious thing.")
    vt.answer_questions(b, j2, ["About a month, twice a week."])
    rnd = vt.current_round(j2)
    assert rnd["cards"] and not {c["action"] for c in rnd["cards"]} & first
    assert all(e["left_out"] == [line] for e in rnd["appraised"] if e["action"] in first)


@pytest.mark.parametrize("line", list(vt.BAD) + list(vt.MISREAD))
def test_every_limit_can_be_reached(line):
    """The rule that tuning must not remove: a suggestion likely to bring on pressure, fear, a sense of being
    forced, outside motivation or incompetence is never given. A limit above the top of the 0-10 scale would
    switch that off without any test noticing, so the strongest rating on any one line must be over its limit.
    (The number itself is not pinned here: where the limit sits is a setting to tune, that it exists is not.)"""
    assert vt.over_limit(appraisal(good=10, **{line: 10})) == [line]


def test_one_point_under_the_limit_is_allowed_but_ranked_lower(monkeypatch):
    b, j = started()
    cands = vt.ranked_actions(j, vt.current_round(j)["scores"])
    top = cands[0][0]
    appraise_with(monkeypatch, lambda i: appraisal(fear=vt.BAD_LIMIT - 1) if i == top else appraisal())
    short, record = vt.appraised_shortlist(b, j, vt.current_round(j)["scores"])
    entry = next(e for e in record if e["action"] == top)
    safe = sorted((e for e in record if not e["left_out"]), key=lambda e: -e["score"])
    assert entry["left_out"] == [] and entry in safe and safe[0] is not entry, "allowed, but no longer first"
    assert entry["score"] < entry["base"] and "fear" in vt.care_note(entry, "the activity")
    assert vt.care_note(next(e for e in record if e["action"] != top), "the activity") == ""


def test_good_ratings_move_an_action_up(monkeypatch):
    b, j = started()
    ranked = vt.current_round(j)["scores"]
    last = vt.ranked_actions(j, ranked)[vt.CANDIDATES - 1][0]
    appraise_with(monkeypatch, lambda i: appraisal(good=10 if i == last else 2))
    short, _ = vt.appraised_shortlist(b, j, ranked)
    assert short[0][0] == last


def test_bad_counts_for_more_than_good():
    worst = appraisal(good=10, fear=vt.BAD_LIMIT - 1)
    plain = appraisal(good=5)
    assert vt.appraisal_score(worst) < vt.appraisal_score(plain)
    assert vt.appraisal_score(appraisal(against=5)) < vt.appraisal_score(appraisal(known=5)), "'against' counts double"


def test_too_few_safe_actions_means_a_second_look_then_fewer_cards(monkeypatch):
    b, j = started()
    ranked = vt.current_round(j)["scores"]
    every = [a for a, _, _ in vt.ranked_actions(j, ranked)]
    assert len(every) > vt.CANDIDATES
    appraise_with(monkeypatch, lambda i: appraisal(pressure=9) if i in every[:vt.CANDIDATES] else appraisal())
    before = b.calls["appraise"]
    short, record = vt.appraised_shortlist(b, j, ranked)
    assert b.calls["appraise"] == before + 2 and short and not {a for a, _ in short} & set(every[:vt.CANDIDATES])
    # nothing safe anywhere: the round has no new cards, and no unsafe action fills it
    appraise_with(monkeypatch, lambda i: appraisal(incompetence=8))
    short, record = vt.appraised_shortlist(b, j, ranked)
    assert short == [] and all(e["left_out"] for e in record)
    give_feedback(b, j, {})
    assert vt.current_round(j)["cards"] == []


def test_an_action_the_appraisal_skips_is_left_out(monkeypatch):
    b, j = started()
    ranked = vt.current_round(j)["scores"]
    top = vt.ranked_actions(j, ranked)[0][0]
    appraise_with(monkeypatch, lambda i: None if i == top else appraisal())
    short, record = vt.appraised_shortlist(b, j, ranked)
    assert top not in [a for a, _ in short]
    assert next(e for e in record if e["action"] == top)["left_out"] == ["not rated"]


def test_a_retried_action_keeps_its_appraisal_and_its_card_is_told_what_to_avoid(monkeypatch):
    appraise_with(monkeypatch, lambda i: appraisal(fear=4))
    b, j = started()
    first = vt.current_round(j)
    aid = first["cards"][0]["action"]
    give_feedback(b, j, {aid: "I was scared to do it."})
    nxt = vt.current_round(j)
    retry = next(c for c in nxt["cards"] if c["action"] == aid)
    assert retry["retry"] and retry["appraisal"]["bad"]["fear"] == 4
    written = [c["prompt"] for c in j["calls"] if c["step"] == f"expand ({aid})"]
    assert len(written) == 2 and all("take particular care that the card does not" in p for p in written)


def test_the_appraisal_prompt_lists_every_line_and_the_profile():
    b, j = started()
    prompt = next(c["prompt"] for c in j["calls"] if c["step"] == "appraise")
    for name in list(vt.GOOD) + list(vt.BAD) + list(vt.MISREAD):
        assert f'"{name}"' in prompt
    assert "{" + "activity}" not in prompt and vt.profile_text(j).splitlines()[0][:20] in prompt


def test_api_backend_waits_and_tries_again_when_the_service_is_busy(monkeypatch):
    anthropic = pytest.importorskip("anthropic")
    httpx = pytest.importorskip("httpx2")   # the HTTP library the SDK uses
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    monkeypatch.setattr(vt.time, "sleep", lambda s: None)
    b = vt.ClaudeAPIBackend("some-model")

    class Msg:
        stop_reason, content = "end_turn", [type("T", (), {"type": "text", "text": "ok"})()]
        usage = type("U", (), {"input_tokens": 1, "output_tokens": 1})()

    def error(status, kind):
        resp = httpx.Response(status, request=httpx.Request("POST", "https://example.invalid"))
        return anthropic.APIStatusError("busy", response=resp, body={"type": "error", "error": {"type": kind}})

    queue = [error(529, "overloaded_error"), error(200, "overloaded_error"), error(429, "rate_limit_error"), Msg()]
    def once(prompt, max_tokens):
        x = queue.pop(0)
        if isinstance(x, Exception):
            raise x
        return x
    b._once = once
    assert b.complete("hi", step="test") == "ok" and not queue
    b._once = lambda prompt, max_tokens: (_ for _ in ()).throw(error(401, "authentication_error"))
    with pytest.raises(anthropic.APIStatusError):
        b.complete("hi", step="test")          # a bad key fails at once; it would only fail again


def test_a_failed_early_tree_is_asked_for_again():
    b = MockBackend()
    j = vt.start(b, "I'm getting into it. I already do the obvious thing.")
    vt._trees[j["key"]].result()
    failed = vt.Future()
    failed.set_exception(RuntimeError("network"))
    vt._trees[j["key"]] = failed
    vt.answer_questions(b, j, ["About a month, twice a week."])
    assert b.calls["tree"] == 2 and j["tree"]["actions"] and vt.current_round(j)["cards"]


@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="set TEST_DATABASE_URL to test the Postgres store")
def test_postgres_store(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", os.environ["TEST_DATABASE_URL"])
    with vt._db() as conn:
        conn.execute("delete from dtr_journals")
    b, j = started()
    assert j["slug"] in vt.list_journals()
    assert vt.find_by_key(j["key"]) == j["slug"]
    assert vt.find_by_key("not-a-key") is None
    back = vt.load(j["slug"])
    assert back["key"] == j["key"] and back["calls"] and back["tree"]["actions"]
    j2 = vt.start(b, "I'm getting into it. I already do the obvious thing.")
    assert j2["slug"] != j["slug"]                       # same activity, never the same slug
    assert len(vt.export_all()) == 2
    with pytest.raises(FileNotFoundError):
        vt.load("missing")
    # the connection is kept open between statements, and replaced when the server has dropped it
    kept = vt._conn[1]
    vt.load(j["slug"])
    assert vt._conn[1] is kept
    with vt._db() as other:
        other.execute("select pg_terminate_backend(%s)", (kept.info.backend_pid,))
    assert vt.load(j["slug"])["key"] == j["key"] and vt._conn[1] is not kept
