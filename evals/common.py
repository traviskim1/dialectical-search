"""Shared pieces of the appraisal test (replay_appraisal.py, replay_round.py, analyze.py, tune.py).

The pilot data is read where it is (../pilot-2026-11-13/all_journals_raw.json) and never copied. Everything
derived from it goes under evals/results/, which is gitignored. Importing this module points value_tree at an
empty DATABASE_URL and a temporary JOURNALS_DIR, so nothing here can touch the real database or real journals.

WHO ANSWERS THE PROMPTS
    --backend queue (the default): no API call is made. A prompt the app wants answered is written to
        evals/results/queue/<run>/<key>.prompt.txt and the script stops that journal there (Pending). Someone
        (a Claude Code subagent) writes the reply to <key>.reply.txt, and the script is run again; it picks the
        reply up and goes on to the next prompt. A run is finished when a pass reports nothing pending.
        `python evals/queue_batches.py <run> <n>` splits what is pending into n lists, one per subagent.
    --backend api: the real model through the API key in .env (value_tree.ClaudeAPIBackend), with every call
        timed and costed (ApiCached). Every reply is kept in evals/results/api/<run>/<key>.json, so a prompt
        is paid for once and re-running a script costs nothing. Every paid call is added to
        evals/results/api/ledger.jsonl, and no call is made once the ledger's total reaches the cap
        (--cap, default $9.50). This is the only way to time the real appraise call.
    --backend mock: the stand-in model, for checking that the scripts run.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import sys
import tempfile
import threading
import time
from concurrent.futures import Future
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "evals" / "results"
PILOT = ROOT.parent / "pilot-2026-11-13" / "all_journals_raw.json"
SETTINGS_BEFORE = ROOT / "evals" / "settings_before.json"

os.environ["DATABASE_URL"] = ""                                     # before value_tree reads .env
os.environ["JOURNALS_DIR"] = tempfile.mkdtemp(prefix="dtr-evals-")
sys.path.insert(0, str(ROOT))

import value_tree as vt  # noqa: E402

PRICE_IN, PRICE_OUT = 2.00, 10.00     # dollars per million tokens, Claude Sonnet 5.5 (thinking is billed as output)
# "a" = v7 as tested on subagents (impact, the 'usually miss' query); "b" = no impact, the for-them query asked
# without the map in view; "c" = the for-them query sees the map, so it does not write an action the tree has again
PIPELINE = "c"
PROFILE_STEPS = ("intake", "update", "for them")   # the calls that make up what the app knows about the person
TUNED = ("BAD_LIMIT", "MISREAD_LIMITS", "GOOD_WEIGHT", "BAD_WEIGHT", "MISREAD_WEIGHT", "CARE_FROM", "CANDIDATES")
LINES = ("GOOD", "BAD", "MISREAD")


# ---------------------------------------------------------------------------------------------------------
# settings: the numbers the appraisal uses, as one plain dict, so a script can score saved ratings under any
# ---------------------------------------------------------------------------------------------------------
def current_settings() -> dict:
    """The appraisal's numbers as they are in value_tree.py right now."""
    s = {name: copy.deepcopy(getattr(vt, name)) for name in TUNED}
    s["WEIGHTS"] = {group: {name: w for name, (w, _) in getattr(vt, group).items()} for group in LINES}
    return s


def settings_named(name: str) -> dict:
    """'now' = value_tree.py as it stands; 'before' = the numbers the test started from (settings_before.json)."""
    return current_settings() if name == "now" else json.loads(SETTINGS_BEFORE.read_text())


def use_settings(s: dict) -> None:
    """Make value_tree use these numbers for the rest of this process (the wording is left alone)."""
    for name in TUNED:
        setattr(vt, name, copy.deepcopy(s[name]))
    for group in LINES:
        table = getattr(vt, group)
        for line, w in s["WEIGHTS"][group].items():
            table[line] = (w, table[line][1])


def use_wording(name: str) -> None:
    """'now' leaves value_tree's wording alone; 'before' puts back the appraisal prompt and the 13 lines as
    they were before the test (evals/wording_before.json), for the rest of this process."""
    if name == "now":
        return
    old = json.loads((ROOT / "evals" / "wording_before.json").read_text())
    vt.PROMPT_APPRAISE = old["PROMPT_APPRAISE"]
    for group in LINES:
        table = getattr(vt, group)
        for line, what in old[group].items():
            table[line] = (table[line][0], what)


def wording_id() -> str:
    """Changes whenever the appraisal's wording does, so saved ratings can say which wording made them."""
    text = vt.PROMPT_APPRAISE + vt.PROMPT_APPRAISE_FORMAT + "".join(
        name + what for group in LINES for name, (_, what) in getattr(vt, group).items())
    return hashlib.sha256(text.encode()).hexdigest()[:10]


# ---------------------------------------------------------------------------------------------------------
# backends
# ---------------------------------------------------------------------------------------------------------
class Pending(Exception):
    """The queue has no reply for this prompt yet. Not a RuntimeError on purpose: value_tree swallows those in
    choose() and expand() and falls back, which would hide a missing reply."""


class QueueBackend:
    """Replies come from files instead of a model call (see the top of this file)."""

    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.model = "claude-sonnet (Claude Code subagent, not the API)"
        self.pending: list[dict] = []
        self._lock = threading.Lock()

    def complete(self, prompt: str, step: str = "", max_tokens: int = 0) -> str:
        key = hashlib.sha256(prompt.encode()).hexdigest()[:16]
        reply = self.folder / f"{key}.reply.txt"
        if reply.exists() and reply.read_text().strip():
            return reply.read_text()
        (self.folder / f"{key}.prompt.txt").write_text(prompt)
        with self._lock:
            if key not in [p["key"] for p in self.pending]:
                self.pending.append({"key": key, "step": step, "tag": getattr(_tag, "value", "")})
        raise Pending(step)

    def report(self) -> int:
        """Write what is waiting for a reply to pending.json; returns how many."""
        (self.folder / "pending.json").write_text(json.dumps(self.pending, indent=1))
        by_step: dict[str, int] = {}
        for p in self.pending:
            by_step[p["step"].split(" (")[0]] = by_step.get(p["step"].split(" (")[0], 0) + 1
        print(f"pending in {self.folder.relative_to(ROOT)}: {len(self.pending)} {by_step or ''}")
        return len(self.pending)


_tag = threading.local()   # which journal the current thread is working on, to spread a queue over subagents


def tag(value: str) -> None:
    _tag.value = value


class OverBudget(Exception):
    """The ledger has reached the cap. Not a RuntimeError, for the same reason as Pending."""


LEDGER = RESULTS / "api" / "ledger.jsonl"
_ledger_lock = threading.Lock()


def spent() -> float:
    """Dollars paid to the API by these scripts so far, over every run (the ledger's total)."""
    if not LEDGER.exists():
        return 0.0
    return round(sum(json.loads(line)["dollars"] for line in LEDGER.read_text().splitlines() if line.strip()), 4)


class ApiCached(vt.ClaudeAPIBackend):
    """The real API backend. Each reply is saved with its seconds, tokens and dollars and never asked for
    twice; each paid call goes on the ledger; nothing is sent once the ledger reaches `cap` dollars.
    `profile_folder`, if given, is where the intake, update and for-them replies are kept, so that several
    runs can share one drawing of the profile and differ only in the appraisal."""

    def __init__(self, model: str, effort: str, folder: Path, cap: float, profile_folder: Path | None = None):
        super().__init__(model, effort)
        self.folder, self.cap, self.profile_folder = Path(folder), cap, Path(profile_folder or folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.profile_folder.mkdir(parents=True, exist_ok=True)
        self.paid: list[dict] = []
        self._local = threading.local()

    def _file(self, prompt: str, step: str) -> Path:
        key = hashlib.sha256(prompt.encode()).hexdigest()[:16]
        return (self.profile_folder if step.split(" (")[0] in PROFILE_STEPS else self.folder) / f"{key}.json"

    def record(self, prompt: str, step: str) -> dict:
        """What the call for this prompt took (seconds, tokens, dollars), from the saved reply."""
        f = self._file(prompt, step)
        return {k: v for k, v in json.loads(f.read_text()).items() if k not in ("prompt", "reply")} if f.exists() else {}

    def complete(self, prompt: str, step: str = "", max_tokens: int = 32000) -> str:
        f = self._file(prompt, step)
        if f.exists():
            return json.loads(f.read_text())["reply"]
        if spent() >= self.cap:
            raise OverBudget(f"the ledger is at ${spent():.2f}, the cap is ${self.cap:.2f}")
        self._local.rows = []
        t0 = time.time()
        reply = super().complete(prompt, step, max_tokens)
        rows = self._local.rows
        row = {"step": step, "tag": getattr(_tag, "value", ""), "seconds": round(time.time() - t0, 2),
               "input_tokens": sum(r["input_tokens"] for r in rows), "output_tokens": sum(r["output_tokens"] for r in rows),
               "model": rows[-1]["model"] if rows else self.model, "attempts": len(rows), "time": vt.now()}
        row["dollars"] = round((row["input_tokens"] * PRICE_IN + row["output_tokens"] * PRICE_OUT) / 1e6, 5)
        f.write_text(json.dumps({**row, "prompt": prompt, "reply": reply}, ensure_ascii=False))
        with _ledger_lock:
            with LEDGER.open("a") as out:
                out.write(json.dumps({**row, "file": str(f.relative_to(RESULTS))}) + "\n")
            self.paid.append(row)
        return reply

    def _once(self, prompt: str, max_tokens: int):
        msg = super()._once(prompt, max_tokens)
        self._local.rows.append({"input_tokens": msg.usage.input_tokens, "output_tokens": msg.usage.output_tokens,
                                 "model": msg.model})
        return msg

    def report(self) -> None:
        by: dict[str, list] = {}
        for r in self.paid:
            by.setdefault(r["step"].split(" (")[0], []).append(r)
        for step, rr in by.items():
            print(f"  {step:10s} {len(rr):3d} calls, mean {sum(r['seconds'] for r in rr) / len(rr):5.1f} s, "
                  f"{sum(r['input_tokens'] for r in rr) / len(rr):6.0f} in / {sum(r['output_tokens'] for r in rr) / len(rr):6.0f} out tokens, "
                  f"mean ${sum(r['dollars'] for r in rr) / len(rr):.4f}, total ${sum(r['dollars'] for r in rr):.2f}")
        print(f"  this pass ${sum(r['dollars'] for r in self.paid):.2f}; ledger total ${spent():.2f} of a ${self.cap:.2f} cap")


def make_backend(kind: str, run: str, cap: float = 9.5, profile_run: str | None = None):
    if kind == "queue":
        return QueueBackend(RESULTS / "queue" / run)
    if kind == "api":
        return ApiCached(os.getenv("API_MODEL", "claude-sonnet-5-5"), os.getenv("API_EFFORT", "medium"),
                         RESULTS / "api" / run, cap, RESULTS / "api" / profile_run if profile_run else None)
    if kind == "mock":
        return vt.make_backend("mock")
    raise ValueError(kind)


# ---------------------------------------------------------------------------------------------------------
# the pilot journals, and putting one back to how it stood when a round was planned
# ---------------------------------------------------------------------------------------------------------
def pilot_journals() -> list[dict]:
    """The 16 journals of the 11/13 pilot (the two others in the file are not pilot runs)."""
    return [j for j in json.loads(PILOT.read_text()) if j.get("mode") == "pilot" and j.get("tree") and j.get("rounds")]


def rating_of(card: dict) -> int | None:
    r = (card.get("review") or {}).get("rating")
    return r if isinstance(r, int) else None


def rated_rounds(j: dict) -> list[dict]:
    """The rounds the appraisal is replayed on: every round with a rated card, or round 1 if nothing was rated."""
    rounds = [r for r in j["rounds"] if any(rating_of(c) is not None for c in r["cards"])]
    return rounds or j["rounds"][:1]


def tree_at_round(j: dict, number: int) -> dict:
    """The stored tree with every action's state as it was when round `number` was planned. In the pilot
    nothing but review_round() changed a state after the intake, and all it did was mark every card of the
    round just judged as done. So: every card shown in this round or a later one goes back to what the
    intake left it as (partial if the intake's update downweighted it, otherwise open)."""
    tree = copy.deepcopy(j["tree"])
    partial = set((j.get("intake_update") or {}).get("partial") or [])
    for rnd in j["rounds"]:
        if rnd["number"] >= number:
            for c in rnd["cards"]:
                tree["actions"][c["action"]]["state"] = "partial" if c["action"] in partial else "open"
    for a in tree["actions"].values():      # and nothing has yet been given in this round or a later one
        a["suggested"] = [n for n in a.get("suggested", []) if n < number]
    return tree


def drop_v6_proposals(tree: dict) -> list[str]:
    """v6's profile update could add things the person might try, from their own words, as open actions.
    v7 no longer does that (what is worth their trying comes from the for-them query), so to see what v7
    itself would give, those actions are taken off the tree. Returns their names."""
    gone = [aid for aid, a in tree["actions"].items() if a.get("source", "tree") != "tree" and a["state"] != "done"]
    for p in tree["principles"].values():     # off every principle, so they are never ranked; the entries stay,
        p["actions"] = [a for a in p["actions"] if a not in gone]    # so their ids are not handed to new actions
    return [tree["actions"][aid]["name"] for aid in gone]


def tree_before_intake(j: dict) -> dict:
    """The tree as the model first returned it: nothing crossed off, and without the actions the intake's
    update added from the person's words."""
    tree = copy.deepcopy(j["tree"])
    added = [aid for aid, a in tree["actions"].items() if a.get("source", "tree") != "tree"]
    for aid in added:
        del tree["actions"][aid]
    for p in tree["principles"].values():
        p["actions"] = [a for a in p["actions"] if a not in added]
    for a in tree["actions"].values():
        a["state"], a["attempts"], a["blocked_by"] = "open", 0, []
    return tree


def closed_stubs(n: int) -> list[dict]:
    return [{"number": i + 1, "closed": "yes", "cards": []} for i in range(n)]


def at_round(j: dict, profile: dict, number: int) -> dict:
    """A working journal: the stored tree as it stood for round `number`, with the given profile."""
    return {"activity": j["activity"], "answer": j["answer"], "qa": j["qa"], "profile": copy.deepcopy(profile),
            "tree": tree_at_round(j, number), "rounds": closed_stubs(number - 1), "calls": [], "boost": [],
            "slug": j["slug"], "key": j["slug"]}


def fresh_profile(backend, j: dict) -> tuple[dict, dict]:
    """What v7 would know about the person when the first round is planned: v7's intake on the stored first
    answer, again with the stored follow-up answers, then v7's profile update on the tree as first built.
    Only the profile is kept; the tree changes that update makes are returned for the record and dropped,
    because the replay uses the tree the tester's cards came from. Returns (profile, what the update did)."""
    jj = {"activity": j["activity"], "answer": j["answer"], "qa": j["qa"], "profile": vt.empty_profile(),
          "tree": tree_before_intake(j), "rounds": [], "calls": [], "boost": []}
    got, waiting = [], None
    for qa in (None, j["qa"]):          # both prompts depend only on stored text, so queue both at once
        try:
            got.append(vt.intake(backend, j["answer"], qa=qa, j=jj))
        except Pending as e:
            waiting = e
    if waiting:
        raise waiting
    for data in got:
        vt.apply_intake(jj, data)
    first_words = j["answer"] + "".join(f"\nQ: {x['q']}\nA: {x['a']}" for x in j["qa"])
    changed = vt.update(backend, jj, first_words, "intake")
    return jj["profile"], changed


def saved_profiles(run: str) -> dict[str, dict]:
    """The profiles a finished run drew (slug -> profile), from its saved file, so that another run can hold
    the profile fixed and change only what comes after it."""
    for path in sorted(RESULTS.glob(f"appraisals_*_run{run}.json")):
        return {j["slug"]: j["profile"] for j in json.loads(path.read_text())["journals"]}
    raise FileNotFoundError(f"no saved run {run!r}")


def run_all(work, journals: list[dict], threads: int) -> tuple[list, int]:
    """work(journal) for every journal, several at a time when the backend is the API (each call only
    waits). Returns (results in the journals' order, how many are waiting for replies)."""
    from concurrent.futures import ThreadPoolExecutor

    def one(j):
        try:
            return work(j)
        except Pending:
            return None

    if threads <= 1:
        done = [one(j) for j in journals]
    else:
        with ThreadPoolExecutor(max_workers=threads) as pool:
            done = list(pool.map(one, journals))
    return [d for d in done if d is not None], sum(1 for d in done if d is None)


def save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False))
