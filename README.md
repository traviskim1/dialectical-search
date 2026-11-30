# Dialectical Search

A research prototype that helps someone get more out of an activity they are getting into: a sport, an
instrument, a craft. They describe what they do and what they want from it. The app builds a hidden map of what
the activity offers, works out where they are on it, and gives them two or three concrete things to try next
time. They go and do the activity, come back, and say how it went. The map and their profile update, and the
next round is chosen from what is still missing.

The app is written so that it knows no activity in advance. Everything about basketball, viola or watercolor
comes from the model at run time, and a test fails if any prompt names an activity.

> **Where the live app comes from.** The website,
> [dialectical-search.streamlit.app](https://dialectical-search.streamlit.app), is deployed from Travis's own
> repo, [traviskim1/dialectical-search](https://github.com/traviskim1/dialectical-search), and not from
> [NUDelta/dialectical-search](https://github.com/NUDelta/dialectical-search). NUDelta's copy is the lab's
> record, with every version from v1 on. Both get the same code on every deploy (see [Deploying](#deploying)).

This README describes **v7**, the current version, which is what the files at the top of the repo are. In
NUDelta's copy each earlier version is one commit in the history (see [Version history](#version-history)).

- [The flow of a session](#the-flow-of-a-session)
- [The value tree](#the-value-tree)
- [The profile](#the-profile)
- [Choosing a round's cards](#choosing-a-rounds-cards)
- [Closing a round](#closing-a-round)
- [Model calls and timing](#model-calls-and-timing)
- [How the code is laid out](#how-the-code-is-laid-out)
- [Running it](#running-it)
- [Deploying](#deploying)
- [Version history](#version-history)

---

## The flow of a session

```mermaid
flowchart TD
    A["Search box<br/>the person describes the activity,<br/>what they do and what they want"] --> B["Intake<br/>extract activity, level 1-10,<br/>knowledge, 'not enough', misc"]
    B --> Q{"Follow-up<br/>questions needed?"}
    Q -- yes --> QA["Up to 3 short questions<br/>(one asks what they want from it)"]
    Q -- no --> T
    B -. "activity name known:<br/>start building the tree in the background" .-> T
    QA --> I2["Intake again<br/>with the answers"] --> T["Value tree<br/>values → principles → actions"]
    T --> U["Profile update<br/>cross off what they already do"]
    U --> P["Plan a round<br/>2-3 cards"]
    P --> D["The person goes and<br/>does the activity"]
    D --> F["Feedback<br/>free, then guided, then general"]
    F --> C["Close the round<br/>classify each card"]
    C --> U2["Profile update<br/>from everything they wrote"]
    U2 --> P
```

A journal can last days or weeks. After the first answer the page URL gets `?j=<key>`, and bookmarking it is how
a person comes back.

## The value tree

The tree is the hidden map of the activity. It is built once, from the activity's name alone, and grows as the
person talks.

```mermaid
flowchart TD
    R(("Activity")) --> V1["Value"]
    R --> V2["Value"]
    R --> V3["Value<br/>(3-5 in all)"]
    V1 --> P1["Principle"]
    V1 --> P2["Principle<br/>(2-4 per value)"]
    V2 --> P3["Principle"]
    V3 --> P4["Principle"]
    P1 --> A1["Action"]
    P1 --> A2["Action<br/>(2-4 per principle)"]
    P2 --> A3["Shared action"]
    P3 --> A3
    P3 --> A4["Action"]
    P4 --> A5["Action<br/>source: for them"]

    classDef shared fill:#fde68a,stroke:#b45309,color:#000
    classDef forthem fill:#bbf7d0,stroke:#15803d,color:#000
    class A3 shared
    class A5 forthem
```

- **Values** are the broad things the activity offers, arranged dialectically. **Principles** are what each value
  asks of the person. **Actions** are concrete things to try.
- An action can sit under several principles, even under different values (yellow). It is stored once, so
  crossing it off crosses it off everywhere.
- Each action has two difficulty ratings from 1 to 10: `overall` and `principle`.
- Actions are added later from two places: the profile update (things the person mentions that the tree lacks)
  and the "for this person" query (green; see below).

The tree stays hidden from the person. Each card has a "fits" line saying in plain words which bigger part of the
activity it belongs to.

## The profile

```mermaid
flowchart LR
    subgraph In the tree
        S1["each action's state:<br/>open · partial · done"]
    end
    subgraph Outside the tree
        L["overall level 1-10"]
        PL["level per principle"]
        K["knowledge lines"]
        NE["'not enough'"]
        M["misc: what they want,<br/>want help with, avoid;<br/>equipment, place, company"]
    end
    UPD["update()"] --> S1
    UPD --> L & PL & K & NE & M
```

`update()` runs after the intake and after every round. It crosses off actions the person already does, marks
others partial, adds actions for things they mention, and moves the level by at most 1 at a time.

## Choosing a round's cards

This is the core of the app: deciding which 2-3 actions to suggest. v7 adds two steps to v6: the **"for this
person"** query and the **appraisal**.

```mermaid
flowchart TD
    FT["'For this person' query<br/>6 actions that answer what they said,<br/>fit how they do it, avoid what they avoid"] --> ADD["New ones added to the tree;<br/>their principles get a boost"]
    ADD --> SP
    SP["Score each principle<br/>gap = 1 − (done + ½·partial) / actions<br/>blended with the for-them boost"] --> RA
    RA["Rank open actions within reach<br/>need − stretch − partial penalty"] --> TOP["Top 12 candidates"]
    TOP --> AP["Appraise: one model call rates each<br/>candidate 0-10 on 13 lines<br/>for this particular person"]
    AP --> LIM{"Over a limit?"}
    LIM -- yes --> OUT["Left out of the round"]
    LIM -- no --> RS["Re-rank<br/>earlier score<br/>+ 1.0 × good (weighted mean)<br/>− 1.5 × worst bad<br/>− 1.0 × worst misread"]
    OUT -. "too few safe?<br/>appraise the next 12 (once)" .-> TOP
    RS --> T8["Top 8"]
    T8 --> CH["Choose 2-3<br/>and a 'moment' for each card"]
    CH --> EX["Write each card<br/>(one call per card, in parallel)"]
```

**Within reach** means `overall ≤ level + 3` and `principle ≤ that principle's level + 3`. The person is assumed
to know a little more than their rating, so the cards skip the basics. Actions about one step above the person
come first.

**The 13 appraisal lines** (Travis's taxonomy of what a suggestion brings on in a person):

| Group | Lines | Limit (left out at or above) |
|---|---|---|
| Good | enjoyment, competence, meaning, relation, exploration | none |
| Bad | pressure, fear, forced, external, incompetence | any one at 6 |
| Misread | known (they already know it), beyond (needs skill they lack), against (goes against what they said; weight 2) | known 6, beyond 8, against 6 |

A candidate the model skips, or leaves a bad or misread line blank for, is left out too. An action over a limit
never fills a round, so a round can have fewer cards, or none. If a chosen action has bad ratings between 3 and
the limit, its card writer is told about them and asked to say what makes it easier or safer.

Every number here is in the `SETTINGS` block at the top of `value_tree.py`.

## Closing a round

Each card's feedback comes in three parts: free text, then 1-2 guided questions aimed at the card's principle
without naming it, then general feedback for the round. The close step (`PROMPT_ASSESS`) sorts each card:

```mermaid
stateDiagram-v2
    [*] --> Suggested
    Suggested --> Done: engaged
    Suggested --> Retry: misinterpreted / afraid / other
    Suggested --> Retry_uncounted: no_chance
    Retry --> Suggested: next round, with a reply
    Retry_uncounted --> Suggested: next round, not counted as a failure
    Retry --> Backtrack: 3 counted failures
    Backtrack --> Blocked: easier actions added toward it
    Blocked --> Suggested: once the easier actions are done
    Done --> [*]
```

A retried card comes back with a reply: a misinterpretation is re-explained, and a fear is affirmed and then the
reasoning explained. On the backtrack, the model names what is in the way as a principle and adds 2-3 easier
actions toward the stuck one, which stays blocked until they are done.

After every card is sorted, everything the person wrote goes through `update()` and the next round is planned.
A done action is never suggested again.

## Model calls and timing

The wait is all model calls. Some run in the background or in parallel to cut it down.

```mermaid
sequenceDiagram
    actor P as Person
    participant App as app.py
    participant VT as value_tree.py
    participant M as Model (Claude API)

    P->>App: first answer
    App->>VT: start()
    VT->>M: intake
    VT-)M: tree (background, from the activity name)
    App-->>P: follow-up questions
    P->>App: answers
    VT->>M: intake again
    M--)VT: tree arrives
    par
        VT->>M: profile update
    and
        VT->>M: for this person
    end
    VT->>M: appraise (12 candidates × 13 lines)
    VT->>M: choose 2-3
    par
        VT->>M: write card a
    and
        VT->>M: write card b
    and
        VT->>M: write card c
    end
    App-->>P: cards
    Note over P: goes and does the activity
    P->>App: feedback, close round
    VT->>M: assess
    par
        VT->>M: profile update
    and
        VT->>M: for this person
    end
    opt 3 failures on one action
        VT->>M: backtrack
    end
    VT->>M: appraise, choose, write cards
```

Measured on the API (Sonnet 5.5, medium effort, 2026-11-25), median per call: intake 2.3 s, update 2.6 s, for
them 6.8 s, appraise 10.7 s, choose 3.9 s, each card 5.3 s. Expect about 30 s after the tree is in and about
30 s to close a round. A round after the first costs about 9 cents.

## How the code is laid out

```mermaid
flowchart LR
    U(["Browser"]) --> APP["app.py<br/>Streamlit page,<br/>no decisions of its own"]
    APP --> VT["value_tree.py<br/>prompts, tree, profile, scoring,<br/>appraisal, rounds, journals"]
    VT --> B{"Backend"}
    B --> API["Claude API<br/>(default)"]
    B --> LOC["Local model<br/>Ollama / LM Studio"]
    B --> CC["claude CLI<br/>(personal testing)"]
    B --> MOCK["mock_backend.py<br/>(tests, click-through)"]
    VT --> ST{"Storage"}
    ST -- "DATABASE_URL set" --> PG[("Postgres<br/>dtr_journals")]
    ST -- unset --> FS[("journals/&lt;slug&gt;/<br/>journal.json, tree.md")]
```

| File | What it is |
|---|---|
| `value_tree.py` | Everything: prompts, backends, the tree, the profile, scoring, the appraisal, rounds, feedback, backtracking, journals. |
| `app.py` | The Streamlit page. It draws what `value_tree.py` decides. |
| `mock_backend.py` | A stand-in model for the tests and for clicking through the page without a model. |
| `test_value_tree.py` | `pytest -q`. Uses the mock model and runs in under a second. |
| `SPEC_v6.md` | Travis's spec for the value tree, with a dated list of later changes. |
| `CLAUDE.md` | The full design notes: every choice, why it was made, and what was checked. Read this before changing anything. |
| `evals/` | Scripts that test the appraisal against the 11/13 pilot. Their outputs (`evals/results/`) are not in the repo, because they are derived from participants' words. |

A journal holds every prompt and raw reply (`calls`), so it is the full log of a session.

**Privacy.** Participants see no sidebar and reach their journal only through its random key. The researcher
sidebar (backend choice, every journal, a researcher view) appears only at `?researcher=1` after entering
`RESEARCHER_PASSWORD`. If that is unset it can't be unlocked.

## Running it

```bash
python -m venv ~/.venvs/dtr && source ~/.venvs/dtr/bin/activate
pip install -r requirements.txt
cp env.example .env        # then fill in ANTHROPIC_API_KEY (and RESEARCHER_PASSWORD)
streamlit run app.py
pytest -q                  # the tests, on the mock model
```

Set `DTR_BACKEND=mock` in `.env` to click through without a model. Online (Streamlit Cloud), put the same
settings in the app's Secrets. Never commit `.env` or `.streamlit/secrets.toml`.

## Deploying

```mermaid
flowchart LR
    L["Local v7 folder<br/>commit on main"] -- "./deploy.sh" --> N["NUDelta/dialectical-search<br/>lab record, v1-v7 history"]
    L -- "./deploy.sh<br/>same files, same message" --> W["traviskim1/dialectical-search<br/>deploy repo"]
    W -- "Streamlit redeploys<br/>on every push" --> S(["dialectical-search.streamlit.app"])
```

Commit, then run `./deploy.sh`. It pushes `main` to NUDelta (remote `origin`) and puts a commit with the same
files and message on top of the deploy repo's own history (remote `website`), which has the v6 commits the app
ran on before. Streamlit Cloud redeploys on every push to the deploy repo, so don't deploy while people are
using the app. If the app looks stale after a push, use Manage app → Reboot app in Streamlit Cloud.

## Version history

Each version is one commit, and is tagged `v1` to `v7`, so `git diff v6 v7` shows exactly what changed between two versions.

```mermaid
timeline
    title Dialectical Search, Oct–Nov 2026
    v1 (Oct 8) : A message that widens the goal : A value polygon of what the activity offers
    v2 (Oct 13) : Invitation cards for the focus and its neighbours : Chat that pushes back and updates the polygon
    v3 (Oct 20) : Moments - cards, go and do it, reflect, then the polygon changes : Journals kept on disk
    v4 (Oct 20) : Moves - when / try / why from experienced practitioners : "Have you thought of this?" check, reframes
    v5 (Nov 6) : v4 + finding out who the person is before writing the moves
    v6 (Nov 25) : Rewrite - value tree and a profile in place of the polygon : Rounds chosen by gaps, Claude API, Postgres
    v7 (Nov 29) : Appraisal of each suggestion for this person : "For this person" query, impact removed
```

| Version | Model of the activity | Unit of use | Main addition |
|---|---|---|---|
| v1 | Value polygon | One message | The idea: widen the person's goal |
| v2 | Value polygon | Invitation cards + chat | Cards for neighbouring values, chat |
| v3 | Value polygon | Moments (days or weeks) | Reflect before the polygon changes; journals |
| v4 | Polygon of clustered moves | Moments | Concrete moves from practitioners |
| v5 | Polygon of clustered moves | Moments | Learn who the person is first |
| v6 | Value tree + profile | Rounds | Fresh, smaller backend; gaps drive the choice |
| v7 | Value tree + profile | Rounds | Appraisal limits; actions written for this person |
