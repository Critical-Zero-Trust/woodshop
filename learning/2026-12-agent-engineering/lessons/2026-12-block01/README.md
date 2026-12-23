# Block 1 lesson: an API-level worker on the cheap model tier

A written record of lesson 1 of block 1 of the December 2026 agent-engineering plan: calling the Claude API from code, what the first runs showed, which properties are still unproven, and the scripts that made the runs.

## What is in this folder

| Folder or file | What it holds |
|---|---|
| `docs/` | The handbook as web pages: the front page (`index.html`, with the quickstart), background, parameters, run evidence, problems, scripts, glossary, the session log, and the style sheets. |
| `scripts/` | The real scripts: [`first_call.py`](scripts/first_call.py), [`setup_check.py`](scripts/setup_check.py), [`run.sh`](scripts/run.sh), [`setup_venv.sh`](scripts/setup_venv.sh) and [`requirements.txt`](scripts/requirements.txt). |
| `.gitignore` | Keeps the virtual environment (`.venv/`) and the saved output (`scripts/evidence/`) out of git. |

Read the [handbook as a web page](https://critical-zero-trust.github.io/woodshop/learning/2026-12-agent-engineering/lessons/2026-12-block01/docs/index.html).

## Run the scripts

From a clone of the repository, in this folder: `scripts/setup_venv.sh` makes a Python 3.13 virtual environment, then `scripts/run.sh setup_check.py setup-check` and `scripts/run.sh first_call.py first-call` run the two lesson scripts and save their output under `scripts/evidence/`. You need `python3.13` on your PATH and an Anthropic API key in the environment variable `ANTHROPIC_API_KEY`; the second script makes a paid request. The handbook's quickstart gives the steps and says which of the scripts the author ran.

## Limits

These scripts are learning code, not hardened: they check only their arguments, the label and the Python version, and they read the API key from the environment through the SDK. The handbook says what was and was not tested: no property it lists has an automated test. The scripts call a paid API. Times of day, the day in file names and run ids, and one commit id are left out of the pages.
