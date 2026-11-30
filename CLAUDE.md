# Dialectical Search v7: the value tree, with an appraisal of each suggestion

v7 is v6 with three changes.

1. Before the 2-3 actions are chosen, each candidate is rated on what it would bring on in this particular person (Travis's taxonomy of good and bad suggestions, 11/24/26; see the next section).
2. The question "what do people at this level usually miss?" is gone. In its place the model is asked what is worth this one person's trying next, going only by what they told us, and its answers go on the tree as candidates (11/25/26; "For this person" below).
3. Impact is gone: no rating, no weight, no wording about it (11/25/26).
 v6's temporary pilot mode is not in v7. v6 is untouched in `../v6-dialectical-search/` (it is the version the 11/13 pilot ran on). Since 2026-11-29 v7 is what the online app runs. This folder is a git repo with two remotes: `origin` (NUDelta/dialectical-search, the lab's record) and `website` (traviskim1/dialectical-search, which Streamlit Cloud deploys from). **Deploy to both, always, with `./deploy.sh`** (Travis, 2026-11-29); never push to only one.

Everything else is v6's: the 10/28 overhaul in `SPEC_v6.md` (Travis's own write-up, kept verbatim, with a dated list of later changes at the end; read it first). Where the rest of this file says "v6", it is describing what v7 inherited. v6 was a fresh, much smaller backend than v5. It doesn't extend v5's code,
because the spec replaces v5's model: the flat 8-12-value polygon becomes a tree, and the per-value moment
becomes a round chosen by gaps in a user profile. What v6 kept from v5:
- the backends (Ollama / Claude / mock; v6 adds the Claude API, now the default);
- the JSON parsing;
- the rule that the app knows no activity (enforced by a test);
- the card write-up style (scene / normally / steps / why), trimmed.

The pilot data: `../pilot-2026-11-13/all_journals_raw.json` (every pilot journal in full) and `../dtr_v6_pilot_inputs_2026-11-13.csv` (one row per answer). Neither is in this folder, and neither should be copied into it or into git.

## What a suggestion brings on in the person (added 2026-11-24)

Travis's taxonomy of what a good and a bad suggestion induce in the person. Before this, a suggestion was chosen only on relevance to the person's context (the principle's need) and on skill level (reach, stretch). Now every candidate is also rated on the lines below for this particular person, and the ratings decide what is suggested together with the earlier score. The 11/13 pilot is where the lines were checked against real reactions (see the table at the end of this section). Pilot mode itself has been removed.

**The lines** (`GOOD`, `BAD` and `MISREAD` in the SETTINGS block; each is `name: (weight, wording)` and the wording goes into the prompt, so it names no activity).

| Group | Line | What is rated, 0-10, for this person |
|---|---|---|
| Good | `enjoyment` | They enjoy the activity more. |
| Good | `competence` | They feel more competent in it. |
| Good | `meaning` | It feels meaningful and their own choice, not forced. |
| Good | `relation` | A stronger relation to the activity, or to other people through it, or care for its individual parts as things to work with and respect rather than discard. |
| Good | `exploration` | They become more inclined to try new things within it. |
| Bad | `pressure` | High tension or pressure while doing it. |
| Bad | `fear` | Fear strong enough to make them pull back from the activity (of getting hurt, of being exposed or judged, of standing out). The nerves of trying something new that they can come through are not this. |
| Bad | `forced` | A feeling that the activity is forced: a rule to obey. |
| Bad | `external` | The idea that they do it for outside reasons (how they look, a target, being held to account) rather than something intrinsic. It counts even when outside reasons are what they say they want. |
| Bad | `incompetence` | Feeling incompetent. |
| Misread | `known` | It tells them what they already do or would find obvious, given how long they have done the activity or anything close to it. Someone with years in it knows its standard, widely taught parts whether or not they mentioned them. |
| Misread | `beyond` | It needs skill or knowledge they don't have yet. |
| Misread | `against` | It goes directly against what they said they want, don't want, worry about or avoid, or ignores the one thing they asked for help with (weight 2: Travis calls this "even worse"). Doing the very thing they avoid in an easier, quieter or more private form still counts; a step that builds toward it without yet doing it does not. |

The three misread lines are Travis's two causes of a bad suggestion (misunderstanding their knowledge, misunderstanding their skill level) and his "even worse" case. The five bad lines are what those causes lead to.

**How the ratings are used** (`appraise`, `appraised_shortlist`, `appraisal_score`, `over_limit`).

1. `ranked_actions()` ranks every open action within reach by the earlier score (need − stretch). The top `CANDIDATES` (12) go to one model call, `appraise` (`PROMPT_APPRAISE`), with the profile. The reply rates every line for every candidate and gives a one-sentence note.
2. **Limits.** A candidate with any bad rating at or above `BAD_LIMIT` (6), `against` at or above 6, `known` at or above 6, or `beyond` at or above 8 (`MISREAD_LIMITS`) is left out of the round. A candidate the reply skips, or leaves a bad or misread line blank for, is left out too. This is the rule that the app never gives a suggestion that leads to pressure, fear and so on.
3. **Score.** The rest are re-ranked by `earlier score + GOOD_WEIGHT × (weighted mean of the five good ratings) − BAD_WEIGHT × (worst bad rating) − MISREAD_WEIGHT × (worst misread rating)`, ratings taken as 0-1. The weights are 1.0, 1.5 and 1.0. Bad uses the worst rating and not the mean, because one strong fear isn't offset by four calm lines.
4. The top 8 go to the choose prompt, which is told they are listed best first on this judgement and to keep to that order unless the person's details give a clear reason not to.
5. If fewer candidates are safe than the round needs, the next 12 are appraised (at most `APPRAISE_BATCHES` = 2 calls). If there still aren't enough, the round has fewer cards. An action over a limit is never used to fill a round, so a round can be empty, and the page then says there are no more suggestions that fit.
6. **Card wording.** `PROMPT_EXPAND` now says to write the card as something to try and find out about, with no pressure, no comparison with others and no outside reasons. A chosen action whose bad ratings are between `CARE_FROM` (3) and the limit has those lines passed to its card call (`care_note`), with the instruction to say what makes it easier or safer.
7. **Record.** `rnd["appraised"]` holds every candidate's ratings, score and `left_out` reasons. `card["appraisal"]` holds the chosen card's. The researcher view lists them under "Appraisals". A retried action is not appraised again and keeps the appraisal it was chosen with.
8. The intake's misc line now also asks for what the person says they want from the activity, want help with, and avoid, because `against` can only be rated from what the profile holds. Since 2026-11-28 one of the follow-up questions asks what they want from the activity whenever they haven't said (`QUESTIONS_RULE`).
9. **A little scary is not a mark against an action** (Travis, 2026-11-28). Trying something that takes some nerve is a good way into new things, so `PROMPT_APPRAISE` tells the model to count that toward the good lines and not as fear. `fear` is for a fright big enough to put them off, and it keeps its hard limit. What they have said they avoid is still caught by `against`.

**Not changed.** The retry of a card the person was afraid of (affirm, explain, ask again; backtrack after 3) is the spec's and still runs. The appraisal keeps fear-inducing actions from being suggested in the first place; it does not replace that handling.

**The pilot ratings, mapped onto the lines.** These are for understanding the lines only. None of this is in a prompt (the app knows no activity).

| What testers rated well (4-5) | Line |
|---|---|
| Sewing: pressing seams, watching the guide line ahead ("working with the fabric" and not forcing it). | `relation` |
| Coffee: a brew log ("a game", a way out of the comfort zone); buying beans (a part of the cycle they hadn't thought about). | `exploration`, `enjoyment` |
| Singing: moving the song to a key that fits (they had thought they were just bad). | `competence` |
| Singing: speaking the lyric, singing to one person (a specific technique for something they care about). | `meaning` |
| Gym: filming a set (more intentional than just doing reps); a backup exercise (keeps it fresh). | `meaning`, `exploration` |
| Watercolor: thumbnails (takes the nerves out of starting). | `competence`, the opposite of `fear` |

| What testers rated badly (1-2) | Line |
|---|---|
| Basketball (5 years in): setting a screen, kicking out. Viola (ex-violinist): matching the principal, a luthier. Coffee: a brew ratio. Sewing: rethreading. All "obvious" or "already do this". | `known` (the most common complaint) |
| Sailing: sailing the lifts (new sailors can't read the wind yet). Badminton: a drop shot they don't know how to hit. Photography: "watch the scene" with nothing to act on. | `beyond`, `incompetence` |
| Gym: try the cable machine, when the whole first answer was about avoiding cables because of standing out. | `against`, `fear` |
| Viola: ensemble advice when the stated problem was moving over from violin. Soccer: team play when they asked for something to do alone. | `against` |
| Gym: a daily protein target (fed a mindset of changing themselves to fit in). | `external`, `pressure` |
| Badminton: a split step ("not about abiding some suggestions, but feeling my rhythm"); return to base every shot ("tiring"). | `forced`, `pressure` |
| Sailing: easing the sheet in a gust (the tester thought it dangerous for a beginner). | `fear` |

One place the pilot and the taxonomy pull apart: the gym tester rated a training log 4 because it would keep them accountable, as "someone who is outcome driven". On the taxonomy that is `external`, so it should count against the card. On 2026-11-29 this was checked by replaying that tester with those words in the profile (`evals/what_if.py`). v7 then proposed the log first, with progress photos and a calendar check-in. After the wording changes of that day (`external` counts even when asked for; the for-them query doesn't feed an outside reason) the photos are left out (`external` 7), the first card is a one-line note on how each exercise felt, and the log is rated 4 and placed third. So it now counts against the card, and it can still be given.

## For this person (added 2026-11-25)

`PROMPT_FOR_THEM` (`for_them_prompt`, `ask_for_them`, `take_for_them`) replaces the old "usually miss" query and its locate step. One call a round. The model is given the profile and the map, told to think about this one person and not about people at their level, and asked for `FOR_THEM_ASKED` (6) concrete actions that:

- answer something they said (what they want, asked for help with, feel they aren't doing enough, or what holds them back);
- are possible in the way they actually do the activity (equipment, place, time, company; alone if they do it alone);
- are new to them and within reach;
- keep clear of what they avoid or worry about. An easier, quieter or more private form of the thing they avoid still counts as the thing they avoid; where it stands between them and what they want, the model gives a step that builds toward it without yet doing it;
- are things to try and find out about, not a number to hit, a rule to keep or a way to look better to others. Where what they say they want is itself an outside reason, the model is told not to feed it and to give something that lets them find what is in the activity itself (2026-11-29).

Where an answer is already on the map the model gives its id; the rest are added to the tree as open actions (`source` "for them", with `answers`: the sentence saying what in the person's words it answers). The principles those answers fall under get the score the old query's answers used to give, with the same weight (`FOR_THEM_WEIGHT / (1 + rounds closed)`), so they reach the 12 candidates and are appraised like any other action. A for-them action can be left out by a limit like any other.

## Checked against the pilot (2026-11-25)

Two rounds of testing, both in `evals/` (`evals/README.md` says how to run them). The write-up is `evals/results/appraisal_report.md`, which is gitignored because it quotes testers.

**First, on subagents** (Travis asked for subagents in place of API calls). The appraisal as first written was replayed three times on the 57 cards the 13 rating testers saw. Changing numbers alone moved nothing by more than the runs differ from each other; the misses were in two lines' wording, which was changed (below). On those ratings the `beyond` limit looked better at 6.

**Then on the API** (Sonnet 5.5, medium effort, 726 calls, $9.65 in all), after impact was removed and the for-them query added. The numbers below are from three runs of the final design, with the fear wording of 2026-11-28.

| | On the API, final design |
|---|---|
| v6 cards testers rated 1-2: left out | 40% |
| v6 cards testers rated 1-2: in the top three places | 2% |
| v6 cards testers rated 4-5: left out (taxonomy cases set aside) | 8% |
| Same-tester pairs the appraisal orders the tester's way (50% is chance) | 72% |
| Top three places held by for-them actions | 82% (60% new, 22% already on the tree) |
| Top three places held by v6 cards rated 1-2 | 1% |
| For-them actions left out by a limit | 3% |
| Rounds with 3 or more candidates left | 100% |
| The appraise call | 10.7 s (median), 2.3 cents |
| The for-them call | 6.8 s (median), 1.2 cents |

What the API run showed:

- **The for-them query is what improves the cards.** In the replay of round 1 it gave the gym tester who avoids the cables a dumbbell squat as a step toward the barbell, looking round the area at a quiet moment, and asking their brother to show them an exercise, which is what that tester had asked for in their review. For 9 of the 13 testers the three cards are clearly closer to what they asked for; for one they are not (a tester whose answers came to six words, which gives it nothing to go on).
- **Where the map already held a good card, it found it.** Of the tree's cards that testers had rated, it named 11 of the 34 rated 4-5 and 1 of the 16 rated 1-2.
- **`beyond` went back to 8.** At 6 it left out 38% of the well-rated cards on the API, against 18% at 8, for ten more points of badly rated ones. The subagent ratings had been kinder near that limit than the real model is.
- **`known` went from 8 to 6.** It leaves out the two "already know this" cards of the five-year player in every run. The only well-rated cards it leaves out are two the testers themselves said they already knew.
- **A floor on the good ratings was tried and not kept.** It left out well-rated cards faster than badly rated ones.
- **The appraisal alone orders tester-rated cards the tester's way 72% of the time on the API** (50% is chance; 79% on subagents; 65% before the fear wording changed). Its limits and the for-them actions do most of the work.
- **The fear wording (2026-11-28) was checked on the same candidate lists.** Ratings of 6 or more on `fear` halved (14 to 7 in 783), well-rated cards wrongly left out fell from 18% to 8%, and a card a tester rated 5 ("film your sets") is no longer left out. The card that tester had said they would never do is still left out in every run, on `against`. Badly rated cards left out fell from 46% to 40%: the daily protein target now sits one point under the `external` limit in two runs of three, where it is ranked last of eleven. A second wording was tried and dropped: it let the cables card through.
- **Candidates the model still rates 4-5 on `fear` are kept but ranked low**, because the score takes off the worst bad rating. Dropping `fear` from the score (limit and care note only) would let them compete for the top places; that is Travis's call.
- **The follow-up question (2026-11-28):** run on the 16 pilot first answers, the intake asks what the person wants from the activity in all 16 (v6 had asked it in 3).

The wording changed in the first round, and kept:

- **`against`**: "Doing the very thing they avoid in an easier, quieter or more private form still goes against it; a step that builds toward it without yet doing it does not. Something they find hard and want to get better at is not something they avoid." The model had read "use the cables at a quieter time" as answering the gym tester's worry. The last sentence was added after the API read a tester's struggle with sketching as avoiding it.
- **`known`**: "... or anything close to it. The standard, widely taught parts of {activity} are known to someone with years in it, whether or not they mentioned them."
- **`PROMPT_APPRAISE`**: what makes them uneasy rates high on the bad lines "however useful it is and however gently it is put".

**Decisions Travis left to Claude (2026-11-29)**, made from the saved ratings and three small API checks ($9.65 spent in all, 726 calls; the limit to ask before passing is $10):

- **`fear` stays in the score.** Taking it out moves 2 of 198 top-three places and agreement with testers goes from 72% to 70%. Scary candidates rank low for other reasons as well.
- **The taxonomy wins when the person asks for an outside reason.** See the training-log paragraph above. One run on the same lists with the new `external` wording: badly rated cards left out 50%, well-rated wrongly left out 8%, pairs 70%; the daily protein target is left out again and nothing left out for good reason came back.
- **The tree stays as it is**, built from the activity's name while the person answers. The for-them query supplies what the tree lacks, and changing the tree would cost the head start with nothing here to measure the gain.
- **The pinned `BAD_LIMIT <= 6` is out of the test.** The test still fails if any limit is put out of reach.
- **The full appraisal stays** (no cheaper limits-only version): its ranking now agrees with testers on about 70% of pairs.
- **The follow-up question earns its place.** Replaying the tester whose answers came to six words, with what they said they wanted in their review added as the answer to it, the top candidates become the story-telling cards, two of which that tester rated 5 in round 2.

What it still gets wrong: more than half the badly rated v6 cards are not left out, though almost none reach the top three. Most rest on something the tester never wrote down. About one candidate in ten is left out in some runs and not in others, nearly always on `against`. The for-them query still sometimes writes an action the map already has under another name. And nobody has rated a for-them card: that they are better is a reading of the testers' comments, not a measurement.

Kept from the pilot work (not temporary): `ClaudeAPIBackend` tries a call again when the service is busy (`API_TRIES`), the page shows a plain "press the button again" message when a model step fails (`model_step`), and a round with no cards left ends with a message. Journals started during the pilot (in v6's database) have `"mode": "pilot"` and a `review` on each card; v7 ignores both and would show them the normal flow.

## Files

| File | What it is |
|---|---|
| `value_tree.py` | Everything: prompts, backends, the tree, the profile, scoring, the appraisal, rounds, feedback, backtracking, journals. |
| `app.py` | The Streamlit page. Draws `value_tree.py`; no decisions of its own. `streamlit run app.py` |
| `mock_backend.py` | A stand-in model for the tests and for clicking through the page without a model. |
| `test_value_tree.py` | `pytest -q`. Covers the tree, shared actions, scoring, the appraisal (limits, that every limit can be reached, score, second batch, care notes), retries, the backtrack, the profile, the tree built ahead, the for-them query (its answers go on the tree, it sees the map, the update adds only what they already do), that nothing rates impact, and that no prompt names an activity. The tests use the mock model, take under a second, and never run in the live app, so they have no effect on its speed. |
| `SPEC_v6.md` | The spec. |
| `evals/` | The appraisal test against the 11/13 pilot: replay, measures, tuning, and a click-through of the page on the mock model. `evals/README.md` says how to run it. `evals/results/` is gitignored (it is derived from testers' words). |
| `journals/<slug>/` | `journal.json` holds everything, including every prompt and raw reply under `calls`. `tree.md` is a readable dump of the tree and profile. |

## The flow (the spec's steps, and where each one lives)

1. **Search box** with Travis's wording (`SEARCH_PROMPT`).
2. **Intake** (`intake`, `PROMPT_INTAKE`). Extracts the ACTIVITY, the knowledge lines, "not enough", an overall level from 1 to 10, and misc details. It also asks up to `MAX_QUESTIONS` short follow-up questions, once. One of them asks what they want from the activity (what draws them to it, what they would like out of it or help with) unless they have already said; the others are asked only if needed.
3. **The tree** (`fetch_tree`, `build`, `PROMPT_TREE`). It goes root → 3-5 dialectical values → 2-4 principles each → 2-4 actions each. When there are follow-up questions, the tree call starts in the background as soon as the intake names the activity (see Speed).
   - An action can sit under several principles, even under different values. It is stored once (`tree["actions"]`), and every parent principle lists its id. Crossing it off therefore crosses it off everywhere, as the spec wants.
   - Each action has `overall` and `principle` difficulty ratings from 1 to 10.
4. **The profile**, in two places:
   - **In the tree:** each action's `state` is open, partial (downweighted) or done (crossed off).
   - **Outside the tree:** `level`, `principle_levels`, `knowledge`, `not_enough` and `misc`.

   `update()` (`PROMPT_UPDATE`) does every profile update. It runs after the intake and after every round. It crosses off actions, downweights others, and adds new actions for things the person mentions that the tree doesn't have, even things unrelated to the cards (the defender's-legs case). It adds only what they already do or have noticed; what they could try next comes from the for-them query (below), which is told what to keep clear of. It also moves the level and adds misc details.
5. **For this person, and underweighted principles** (`ask_for_them`, `take_for_them`, `score_principles`).
   - The for-them query (see "For this person") is asked in the background alongside the profile update (`start_for_them`), so it reads the profile as it was before that update. Its answers go on the tree as open actions.
   - Each principle's gap is `1 − (done + 0.5·partial) / its number of actions`.
   - The gap is blended with where the for-them answers fell (earlier answers count more). The weight on that is `FOR_THEM_WEIGHT / (1 + rounds closed)`, so 0.6, then 0.3, then 0.2, and so on: heavy at the start and lighter as the profile fills in.
6. **Choosing 2-3 actions** (`ranked_actions`, `appraised_shortlist`, `choose`, `expand`).
   - The ranking holds open actions that are within reach: `overall ≤ level + AWARENESS + 2` and `principle ≤ that principle's level + AWARENESS + 2` (AWARENESS = 1: the person is assumed to know a bit more than their rating, so the cards skip the basics). The tree prompt is told to be selective and leave out the obvious basics, not to cover every way of acting. Candidates come from every principle and are ranked by `need − STRETCH_WEIGHT × stretch − PARTIAL_PENALTY if partial`, where need is the principle's score. The top 12 are appraised for this person (see "What a suggestion brings on in the person"): the ones over a limit are left out, the rest are re-ranked, and the top 8 go to the choose prompt.
   - Knowing a lot about one principle therefore unlocks harder actions in it, as the spec's example describes.
   - Actions about one step above the person come first.
   - The model picks from the shortlist using the misc details, and gives each pick a one-line `moment` for its card, different from each other and from the scenes of any retried cards in the round.
   - The cards are then written one call per card, all at the same time. Each call is given the whole list of this round's actions with their moments and writes one of them. A retried action keeps the scene its last card had (`last_scene`).
7. **Feedback.** It comes in three parts:
   - free feedback per card (`FREE_QUESTION`);
   - then 1-2 guided questions per card (`PROMPT_GUIDED`), aimed at the action's principle without naming it;
   - then general feedback (`GENERAL_QUESTION`).
8. **Close** (`close_round`, `PROMPT_ASSESS`). Each card is classified as engaged, misinterpreted, afraid, no_chance or other.
   - **Engaged:** the action is crossed off.
   - **Misinterpreted, afraid or other:** the action comes back next round with a reply. A misinterpretation is challenged and re-explained. A fear is affirmed, then the reasoning is explained.
   - **No_chance:** the action comes back, and the attempt doesn't count toward the limit.
   - **After 3 counted failures:** `backtrack()` (`PROMPT_BACKTRACK`) names what's in the way as a principle (an existing one or a new one). It adds 2-3 easier actions toward the stuck action, blocks the stuck action until those are done (`blocked_by`), and puts that principle at the top (`j["boost"]`) until it's covered.
   - Everything written (cards plus general) then goes through `update()`, and the next round is planned.

## Privacy (for running it online)

- Participants see no sidebar. Each journal has a random `key`; after the first answer the URL gets `?j=<key>`, and bookmarking it is how a participant comes back. `find_by_key()` is the only way a participant reaches a journal (slugs are guessable, keys aren't).
- The sidebar (backend choice, every journal, researcher view) appears only on `?researcher=1` after entering `RESEARCHER_PASSWORD` (env var or Streamlit secret). Unset means it can't be unlocked, so a deploy fails closed. Locally, put the password in `.env`.
- Participants use the backend named in `DTR_BACKEND`, default `api`: `ClaudeAPIBackend`, Sonnet 5.5 (`API_MODEL`) at effort `API_EFFORT` (medium), paid from API credits via `ANTHROPIC_API_KEY`, with server-side refusal fallback on. Ollama (`local`) and the personal-plan `claude` backend are only used when picked in the researcher sidebar.
- **Storage.** With `DATABASE_URL` set, journals live in one Postgres table `dtr_journals` (slug, key, activity, updated, data jsonb), created on first use; slugs get a random suffix so concurrent users never collide. Unset, they're files in `JOURNALS_DIR` as before. A journal holds every prompt and raw reply (`calls`), so it is the full log. The researcher sidebar has "Download all journals (JSON)".
- Testing the store: `TEST_DATABASE_URL=postgresql:///dtr_test pytest -q` (local `createdb dtr_test`); without it that test is skipped.

## Speed

The wait is all model calls. On real Sonnet 5.5 sessions the wait after the follow-up questions was 65-105 s (second intake ~5 s, tree 25-70 s, then update, the old miss and locate calls, choose and expand at ~4, 5, 3, 4 and 14 s), and closing a round took ~35-40 s. After the 2026-11-12 changes it was whatever is left of the tree plus ~15 s, and ~15 s to close a round. The appraise call (2026-11-24) adds about 11 s to each of those, measured on the API on 2026-11-25. The for-them call takes about 7 s; it runs alongside the update (about 3 s), so it adds about 4 s. Expect roughly 30 s after the tree, and 30 s to close a round. The order of calls:

```
first answer      intake
  questions shown   tree ........................... (background, while they type)
answers           intake
                  update (intake)  |  for them (background; it needs the tree, so it starts when the tree is in)
                  appraise
                  choose
                  expand a | expand b | expand c
close a round     assess, then update (round n)  |  for them (background, started first)
                  [backtrack]
                  appraise
                  choose
                  expand a | expand b | expand c
```

Changes that leave every prompt as it was (2026-11-11):

- **The tree is built ahead** (`prefetch_tree`, `PREFETCH_TREE`). The tree prompt needs only the activity's name, so `start()` hands it to a background thread when there are questions, and `build()` picks the result up (`_trees`, keyed by the journal's key). If the early call failed or the server restarted in between, `build()` asks for the tree itself. Someone who never answers the questions still costs one tree call (about 6 cents on Sonnet 5.5); `PREFETCH_TREE = False` stops that.
- **The database connection stays open** (`_query`). Connecting took ~0.2 s and a statement ~0.03 s, and the page loads the journal on every click. A dropped connection is replaced once and the statement run again.
- **The model client is shared** (`make_backend` in `app.py`, `st.cache_resource`).

Changes that alter what the model is given (2026-11-12, Travis's choice):

- **The for-them query runs alongside the update**, from the profile as it stood before the update (this was first done for the old "usually miss" query). The knowledge lines the update adds from the newest feedback reach it one round later.
- **One call per card, at the same time.** The cards can't see each other's text, so each call is told the moment every card is set in: the choose call writes a moment per pick (about a second more on that call), and a retried action keeps its last scene. A round is as slow as its slowest card call.

Measured on the API (2026-11-25, Sonnet 5.5 at medium effort, median seconds and mean cost a call): intake 2.3 s, 0.4 cents; update 2.6 s, 0.8 cents; for them 6.8 s, 1.2 cents; appraise 10.7 s, 2.3 cents; choose 3.9 s, 0.7 cents; each card 5.3 s, 0.9 cents. A round after the first costs about 9 cents.

Calls made in the background are logged when they are collected; `calls` is kept in time order (`log_calls`). Still one after another, because each needs the one before: assess → update, and appraise → choose → expand. The appraise call (added 2026-11-24) is one more call in that chain on every round; it rates 12 candidates on 13 lines and is now the slowest step after the tree (about 2,500 tokens in and 1,750 out). It needs the profile after the update, so it can't run alongside it. Lower effort for the small steps is the remaining untried option.

## Many people at once

Checked on 2026-11-12 for the 15-person pilot.

- **The API account's limits** for Sonnet 5.5 are 4,000 requests, 2,000,000 input tokens and 400,000 output tokens a minute (read from the response headers). Fifteen people starting in the same minute use about 100 requests and 100,000 output tokens, so there is no queue to manage.
- **Busy or dropped calls** are tried again up to `API_TRIES` times with growing waits, on top of the SDK's own retries. A bad key or a bad request fails at once.
- **One process serves everyone** on Streamlit Cloud: each visitor is a thread, background calls share a 64-worker pool, and the database is one kept-open connection behind a lock (a statement takes ~30 ms, so people queue for it unnoticeably).
- **Simulated load.** 15 and then 40 people at once, with a slowed-down mock model and a local Postgres, each going through intake, questions and two reviewed rounds: all finished, no errors, nothing stuck, and every journal held only its own person's data.
- **Things only the day can show:** Streamlit Cloud's free tier has about 1 GB of memory and puts an unused app to sleep, so open the app a few minutes before people arrive. After a push, Streamlit Cloud runs the new `app.py` but keeps modules it already imported; on 2026-11-12 that left the live app on an old `value_tree` (stale behaviour once, an error once). `reload_changed_modules()` at the top of `app.py` now reloads `value_tree` when its file has changed. If the app still looks wrong after a push, use Manage app → Reboot app. Don't push during a session with people in it: a reload drops trees being built ahead.

## Choices the spec left open (ask Travis before changing)

- **The numbers.** All the numbers are in the SETTINGS block at the top of `value_tree.py`: 3-5 values, 2-4 principles, 2-4 actions, `STRETCH` = 2, `AWARENESS` = 1, `STRETCH_WEIGHT` = 0.05, `PARTIAL_PENALTY` = 0.25, `FOR_THEM_WEIGHT` = 0.6, `FOR_THEM_ASKED` = 6, partial = 0.5, 3 questions, 3 attempts. For the appraisal: every line's weight (all 1 except `against` = 2), `BAD_LIMIT` = 6, `MISREAD_LIMITS` (`known` 6, `beyond` 8, `against` 6), `GOOD_WEIGHT` = 1.0, `BAD_WEIGHT` = 1.5, `MISREAD_WEIGHT` = 1.0, `CANDIDATES` = 12, `APPRAISE_BATCHES` = 2, `CARE_FROM` = 3. The rest of the numbers were picked by Claude and haven't been tuned on real runs. The appraisal's were checked against the pilot on 2026-11-25, on the API (see "Checked against the pilot"): `known` moved from 8 to 6 and the others held. `CANDIDATES`, `APPRAISE_BATCHES` and `CARE_FROM` were not part of that check; at `CARE_FROM` = 3 about six in ten of the candidates left in carry a care note to their card's writer.
- **Misc details.** They live outside the tree in `profile["misc"]`. The spec said it was unclear where they should go. They reach the choose, expand, assess and backtrack prompts through `profile_text()`.
- **Shared actions** have one pair of difficulty ratings. The "principle" check uses the person's best level among the action's parent principles.
- **"Won't be suggested again for a while"** is implemented as: done actions are never suggested again.
- **Level changes.** The overall level moves by at most 1 per update, so one enthusiastic reflection can't jump it.
- **The tree stays hidden** from the participant, as in v5. Each card has a "fits" line that says in plain words what bigger part of the activity it belongs to, without the hidden label. The spec asks that people see how each action fits, so this is the main place to revisit.
- **No chat.** The spec has none, so v5's chat isn't in v6. Every word the participant writes, and every prompt and reply, is saved in `journal.json`.

## Not done yet

- Nobody has rated a for-them card. The next session with people is the first real test of whether they are better, and of the five bad lines, which the pilot never asked about.
- The second look (when fewer than three candidates are safe, twelve more are appraised) has never happened on real ratings.
- Rounds after the first were not replanned on the API, and the retry and backtrack paths have only run on the mock model.

- Real runs (2026-11-11, Travis's basketball answer): Sonnet 5.5 via the API gives named, well-spread actions and good first cards (space the floor, help side, shot-ready) in ~90 s for ~$0.13 per first round. Qwen3.5-9B runs but rates most of the stronger actions as too hard for a beginner (they fall out of reach), invents some names, and the profile update can turn the person's own sentences into junk actions ("Casual Play").
- No eval like v5's `evals/` (for example, a goal-state check that a new player with Travis's basketball answer gets screens, boxing out and cuts first). That eval would carry over well.
- Researcher notes and journal export from v5 aren't ported.
