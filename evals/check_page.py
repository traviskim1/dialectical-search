"""Step 1 of the appraisal test: click through the page on the mock model, with no browser.

Run from the project folder:   python evals/check_page.py
It drives app.py with Streamlit's own test harness (the same script the browser runs): the search box,
the follow-up question, a round of cards, free feedback, the guided questions, general feedback and
closing the round. It uses the mock backend, an empty DATABASE_URL and a temporary journals folder, so
no model is called and nothing real is touched. It prints what it saw and exits non-zero on a problem.
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))
os.environ["DATABASE_URL"] = ""                      # set before value_tree reads .env
os.environ["DTR_BACKEND"] = "mock"
os.environ["JOURNALS_DIR"] = tempfile.mkdtemp(prefix="dtr-page-check-")

from streamlit.testing.v1 import AppTest  # noqa: E402


def press(at, label):
    button = next(b for b in at.button if b.label == label)
    return button.click().run()


def check(at, what):
    assert not at.exception, f"{what}: the page raised {[e.value for e in at.exception]}"
    assert not at.error, f"{what}: the page showed an error: {[e.value for e in at.error]}"
    print(f"ok  {what}")


at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
check(at, "search box shown")
assert at.text_area[0].label.startswith("Tell me about an activity")

at.text_area[0].input("I'm getting into it. I already do the obvious thing.")
at = press(at, "Search")
check(at, "intake ran; follow-up question shown")
assert len(at.text_input) == 1, "the mock asks one follow-up question"
assert at.query_params.get("j"), "the private link is set after the first answer"

at.text_input[0].input("About a month, twice a week.")
at = press(at, "Continue")
check(at, "questions answered; tree built; round 1 shown")
assert any(s.value.startswith("Round 1") for s in at.subheader)
titles = [m.value for m in at.markdown if m.value.startswith("#### ")]
assert 2 <= len(titles) <= 3, f"round 1 should have 2-3 cards, got {titles}"
print("    cards:", [t[5:] for t in titles])

free = [t for t in at.text_area if t.key and t.key.startswith("free-1-")]
assert len(free) == len(titles)
free[0].input("I was scared to do it.")              # the mock reads this as 'afraid': it comes back as a retry
for t in free[1:]:
    t.input("It went fine.")
at = press(at, "Next")
check(at, "free feedback saved; guided questions shown")
guided = [t for t in at.text_area if t.key and t.key.startswith("g-1-")]
assert len(guided) >= len(titles)
for t in guided:
    t.input("They were nearby.")
next(t for t in at.text_area if t.key == "gen-1").input("I noticed something new on my own.")
at = press(at, "Close this round")
check(at, "round 1 closed; round 2 shown")
assert any(s.value.startswith("Round 2") for s in at.subheader)
assert at.info and "Try it again" in at.info[0].value, "the card they were afraid of comes back with a reply"
assert any("Past rounds (1)" in e.label for e in at.expander)
titles2 = [m.value for m in at.markdown if m.value.startswith("#### ")]
assert 2 <= len(titles2) <= 3
print("    cards:", [t[5:] for t in titles2])

# the journal on disk holds the appraisals of both rounds
import value_tree as vt  # noqa: E402
j = vt.load(vt.list_journals()[0])
assert [bool(r["appraised"]) for r in j["rounds"]] == [True, True]
assert all(c["appraisal"] for r in j["rounds"] for c in r["cards"])
print("ok  journal saved with appraisals for every card;", len(j["calls"]), "model calls logged")
print("ALL OK")
