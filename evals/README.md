# The appraisal test

These scripts test v7's appraisal step (CLAUDE.md, "What a suggestion brings on in the person") against
the 11/13 pilot, and tune its limits and weights. The pilot data is read where it is
(`../pilot-2026-11-13/all_journals_raw.json`) and is never copied here. Everything the scripts write goes to
`evals/results/`, which is gitignored, because it is derived from participants' words. Nothing in this
folder outside `results/` holds any of their words.

Every script sets `DATABASE_URL=""` and a temporary `JOURNALS_DIR` before it imports `value_tree`, so none of
them can touch the real database or real journals. Run them from the project folder with the project's
Python (`~/.venvs/dtr/bin/python`).

| Script | What it does | Calls a model? |
|---|---|---|
| `check_page.py` | Clicks through the page on the mock model: search box, question, a round, feedback, closing the round. | No |
| `replay_appraisal.py --run NAME` | Re-runs v7's intake and profile update on each pilot journal's stored answers, asks v7's for-them query, and then appraises the cards the tester saw together with the rest of v7's top 12. Saves every rating to `results/appraisals_<wording id>_run<NAME>.json`. | Yes |
| `replay_round.py --label L --run NAME` | Runs v7's whole first round (`plan_round`) for each pilot journal and writes it next to what v6 gave, with the tester's comments: `results/round1_L.md` and `.json`. | Yes |
| `analyze.py --settings now\|before` | The measures: bad cards left out, good cards wrongly left out, rank agreement with the testers, which line caught each bad card, how each line's scale is used, run-to-run movement. Writes `results/metrics_<pipeline>_<wording id>_<settings>.json`. `--wording` and `--pipeline` pick older ratings. | No |
| `tune.py one` / `search` / `check K=V ...` | Tries other limits and weights (and a floor on the good ratings) on the saved ratings: one setting at a time, a grid judged with one tester held out at a time, or one hand-picked set. | No |
| `what_if.py --slug S --qa FILE` | Replays one tester's first round with extra follow-up answers added (for example what they would have said to the "what do you want from it" question, taken from their review), and prints what the for-them query proposes and how each candidate is rated. The answers file lives under `results/`. | Yes |
| `queue_batches.py RUN N` | Splits the prompts a queue run is waiting on into N lists, one per subagent. | No |

`settings_before.json` holds the limits and weights the first test started from, and `wording_before.json` the
appraisal's wording as it was then (`--settings before`, and `--wording before` on `replay_round.py`). Neither
holds any participant text. The write-up of both rounds of testing is `results/appraisal_report.md`.

Saved ratings carry the id of the appraisal's wording and a pipeline letter (`common.PIPELINE`), and
`analyze.py` and `tune.py` read only the ones that match the code as it is now, so ratings made by different
versions are never mixed:

- `a`: v7 as first tested (impact, the "usually miss" query), on subagents. Runs 1 to 3.
- `b`: no impact, the for-them query asked without the map in view, on the API. Runs api1 to api3.
- `c`: the for-them query sees the map (current), on the API. Runs c1 to c3; c2 and c3 reuse c1's profile and
  for-them replies (`--profile-run c1`) and draw only the appraisal again. Runs d1 to d3 are the same lists and
  profiles (`--profile-run c1 --profile-from c1`) rated with the fear wording of 2026-11-28, which is the
  current wording, so `analyze.py` reads those by default. Run e1 is a second fear wording that was tried and
  dropped. Run f1 is the same lists again after the `external` wording of 2026-11-29, which is the current
  wording, so `analyze.py` reads f1 by default; `--wording <id>` reads any of the others (the id is in each
  file's name; d1 to d3 are `e547e4c6e3`).

## Who answers the prompts

The two replay scripts take `--backend`:

- `queue` (the default). **No API call is made.** Each prompt the app would send is written to
  `results/queue/runN/<key>.prompt.txt` and the script stops that journal there. A Claude Code subagent
  reads the prompt and writes its reply to `<key>.reply.txt`; running the script again picks the reply up
  and moves on to the next prompt. A run takes three passes (intake, profile update, appraisal; a round
  replay then needs choose and the cards). After each pass:

  1. `python evals/queue_batches.py runN 6` writes the batch files and prints their paths.
  2. Give each batch file to its own subagent (Sonnet), with the instruction to read each `PROMPT` file as a
     complete, self-contained request, answer it as if it were the only thing it had been shown, and write
     only the JSON asked for to the `REPLY` path.
  3. Run the replay script again.

  A reply is found by the hash of its prompt, so a prompt that hasn't changed is never asked twice. That is
  why `replay_round.py` with new limits reuses the ratings it already has and only asks for a new choice
  where the shortlist really changed, and why new wording (a different prompt) asks for everything again.

- `api`: the real model through the API key in `.env` (`common.ApiCached`). Every reply is saved in
  `results/api/<run>/<key>.json` with its seconds, tokens and dollars, so a prompt is paid for once and a
  re-run costs nothing. Every paid call is added to `results/api/ledger.jsonl`, and no call is made once the
  ledger's total reaches `--cap` (default $9.50). `python evals/replay_appraisal.py --run c4 --backend api`
  costs about $1; `--only <part of a slug>` tries one journal first for a few cents. The 2026-11-25 test
  made 562 calls for $6.67, and the follow-ups of 2026-11-28 and 11-29 another 164 for $2.98 ($9.65 in all, against a limit of $10 to ask before passing).

- `mock`: the stand-in model, to check that the scripts run.

**What the subagent route does and does not show.** A subagent is Claude Sonnet running inside Claude Code,
not the app's own call (Sonnet 5.5 through the API at medium effort, one prompt per call, no system
prompt). The prompts are byte-for-byte the app's, and separate runs go to separate subagents, but a
subagent answers three or four prompts in a row and may rate a little differently from the bare API call.
Treat the spread of ratings and the run-to-run movement as a good first reading, and re-run with
`--backend api` before trusting a limit that sits right at the edge. This was borne out on 2026-11-25: a
limit chosen on subagent ratings (`beyond` at 6) left out twice as many well-rated cards on the API and was
put back.
