# Lesson 6 handbook: what is thinking

A written record of lesson 6 of the December 2026 agent-engineering plan: extended (adaptive) thinking, effort levels and the token ceiling, on one question (tires for a muscle car) with a made-up tire tool, on a cheap model. It says what the runs showed, marks each answer to the learner's questions as proved by runs here or taken from documentation, says what the learner got wrong, and defines the words it uses. The scripts it runs are published here.

## What is in this folder

| Folder or file | What it holds |
|---|---|
| `docs/` | The handbook as web pages: how to do the lesson (`index.html`), the sequence diagrams (`system.html`), the production patterns (`ov1.html`), the learner's points and questions with sourced answers (`questions.html`), the wrong ideas (`wrong.html`), the glossary, and its style sheet. The pages use the style sheets of the Block 1 handbook. |
| `scripts/` | The lesson script [`road_trip.py`](scripts/road_trip.py), the local check of the question's figures [`launch_check.py`](scripts/launch_check.py), the experiment script [`think_experiment.py`](scripts/think_experiment.py) and the helper [`run.sh`](scripts/run.sh). |

Read the [handbook as a web page](https://critical-zero-trust.github.io/woodshop/learning/2026-12-agent-engineering/lessons/2026-12-lesson06/docs/index.html).

## Run it yourself

1. Set up the environment: [Block 1 handbook, section 3, part A, steps 1 to 4](https://critical-zero-trust.github.io/woodshop/learning/2026-12-agent-engineering/lessons/2026-12-block01/docs/index.html#section-3-part-a) (clone the repository, have Python 3.13, run the Block 1 `scripts/setup_venv.sh`, set `ANTHROPIC_API_KEY`).
2. In the same terminal, from the Block 1 lesson folder where part A left you: `cd ../2026-12-lesson06/`, then `scripts/run.sh launch_check.py` (no request and no API key needed) or `scripts/run.sh road_trip.py high` (needs `ANTHROPIC_API_KEY`). If `ANTHROPIC_API_KEY` is not set (or is empty) in this terminal (a new terminal window does not have it), the script stops with a long traceback ending in `TypeError: "Could not resolve authentication method. ..."` and exit code 1: export the key in this terminal and run it again. If a key is set but wrong, the traceback ends in a line that starts `anthropic.AuthenticationError: 401`, and the rest of the line depends on the value (for example `invalid x-api-key` for a made-up value shaped like a key, `Invalid bearer token` for the unchanged `your-key-here`); the exit code is 1. `scripts/run.sh think_experiment.py MODEL EFFORT VARIANT [MAX_TOKENS]` is described, with its valid values, in the handbook's last step of "Thinking in action"; it has no usage message. `scripts/run.sh` runs a script with the Python 3.13 virtual environment that step 3 made in the Block 1 lesson folder and refuses any other Python. If your clone does not keep the execute bit, use `bash scripts/run.sh`.

`road_trip.py` and `think_experiment.py` make paid requests; one `road_trip.py` run cost about 0.003 US dollars at the model's list price, as the handbook says. At max effort with the 32,000-token ceiling the handbook's runs were cut off without an answer. The token figures in the handbook's run tables are totals over all the requests of a run, while the ceiling applies to each request.

## Course code

`scripts/road_trip.py` adapts the example script of the course lesson "What is thinking?" (https://academy.claude.com/courses/claude-platform-101/what-is-thinking): the loop, the thinking and effort settings, the printing of thinking, text, stop reason and tool calls, and two comments are the course's; the tire tool, the question, the data, the model id, the turn cap and the model, turn and usage lines are the learner's. The course's code in it is the course provider's and is not covered by this repository's licences; the header of the file says so, and so does the NOTICE file at the root. `scripts/think_experiment.py` adapts the loop and the printing of replies and tool calls from the same example, with its own prices, question variants and cost cap; its header says so and the NOTICE file names it. The handbook's page quotes of the script show the adapted file.

## Limits

This is learning material, not a tested design, and the code is learning code, not hardened. Every figure comes from single runs; the handbook marks each answer as proved by runs here or taken from documentation. The runs were made by the owner with the author's own run tool, which is not published, with the author's own key; nobody has run the published scripts from a clone of this repository with a real key (they were checked offline against a stand-in for the `anthropic` package, in tests that are not published). Times of day, the day in run ids and the author's folder names are left out of the pages, and run ids are shown as their names without the time part. The pages link the course and the vendor's documentation; one statement (pattern i) comes from a vendor community article that the page does not name or link; it has not been checked against the vendor's admin guide. Run names such as lesson6-haiku-dump are the author's kept runs; their files are not published here. The learner's points and questions are quoted with their spelling unchanged.
