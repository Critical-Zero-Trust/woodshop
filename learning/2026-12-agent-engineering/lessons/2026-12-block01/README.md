# Block 1 lesson: an API-level worker on the cheap model tier

A written record of lesson 1 of block 1 of the December 2026 agent-engineering plan: calling the Claude API from code, what the first runs showed, which properties are still unproven, and the scripts that made the runs.

## What is in this folder

| Folder or file | What it holds |
|---|---|
| `docs/` | The handbook as web pages: the front page (`index.html`, with the quickstart), background, parameters, run evidence, problems, scripts, glossary, the session log, and the style sheets. |
| `scripts/` | The real scripts: [`first_call.py`](scripts/first_call.py), [`setup_check.py`](scripts/setup_check.py), [`run.sh`](scripts/run.sh), [`setup_venv.sh`](scripts/setup_venv.sh) and [`requirements.txt`](scripts/requirements.txt). |
| `.gitignore` | Keeps the virtual environment (`.venv/`) and the saved output (`scripts/evidence/`) out of git. |

Read the [handbook as a web page](https://critical-zero-trust.github.io/woodshop/learning/2026-12-agent-engineering/lessons/2026-12-block01/docs/index.html).

Lesson 4 of the same block, the agent loop, has its own [handbook](https://critical-zero-trust.github.io/woodshop/learning/2026-12-agent-engineering/lessons/2026-12-lesson04/docs/index.html); it links back to this one.

The later lessons of the plan have their own handbooks: [lesson 5, what is tool use](https://critical-zero-trust.github.io/woodshop/learning/2026-12-agent-engineering/lessons/2026-12-lesson05/docs/index.html), [lesson 6, what is thinking](https://critical-zero-trust.github.io/woodshop/learning/2026-12-agent-engineering/lessons/2026-12-lesson06/docs/index.html), [lesson 7, built-in tools](https://critical-zero-trust.github.io/woodshop/learning/2026-12-agent-engineering/lessons/2026-12-lesson07/docs/index.html), [lesson 8, skills](https://critical-zero-trust.github.io/woodshop/learning/2026-12-agent-engineering/lessons/2026-12-lesson08/docs/index.html) and [the totals() lesson](https://critical-zero-trust.github.io/woodshop/learning/2026-12-agent-engineering/lessons/2026-12-totals/docs/index.html). Lessons 5 and 6 use the environment from section 3, part A of this handbook; lessons 7 and 8 each have their own setup; the totals() lesson needs only its steps 1 and 2.

## Run the scripts

Follow the handbook's quickstart, [section 3, part A (steps 1 to 4) and part B](https://critical-zero-trust.github.io/woodshop/learning/2026-12-agent-engineering/lessons/2026-12-block01/docs/index.html#section-3-part-a): **part A, set up the environment:** (1) clone the repository and `cd` into this folder; (2) have `python3.13` on your PATH; (3) run `scripts/setup_venv.sh`, which makes a Python 3.13 virtual environment; (4) set `ANTHROPIC_API_KEY` in your environment. **Part B, run the checks:** `scripts/run.sh setup_check.py setup-check` and `scripts/run.sh first_call.py first-call` run the two lesson scripts and save their output under `scripts/evidence/`. You need an Anthropic API key; the second script makes a paid request. Without the key, or with a wrong one, a script stops with an error and exit code 1 (the handbook says which), and `run.sh` still saves that run as the next numbered file. The environment script `scripts/setup_venv.sh` installs quietly and can take a few minutes. The handbook's quickstart says what was run, and by whom.

## Course code

`scripts/first_call.py` is adapted from the request example of the course's lesson 1. The course's code in it is the course provider's and is not covered by this repository's licences; see the NOTICE file at the root of the repository.

## Limits

These scripts are learning code, not hardened: they check only their arguments, the label and the Python version, and they read the API key from the environment through the SDK. The handbook says what was and was not tested: no property it lists has an automated test. The scripts call a paid API. Times of day, the day in file names and run ids, and one commit id are left out of the pages.
