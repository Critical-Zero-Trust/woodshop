# Lesson 4 handbook: the agent loop

A written record of lesson 4 of the December 2026 agent-engineering plan: the agent loop, in which your code sends a request, runs the tool the model asked for, sends the result back and repeats. It says what three kept runs showed, which properties are still unproven, what the learner drew and asked, and which words it uses. The script it runs is published here.

## What is in this folder

| Folder or file | What it holds |
|---|---|
| `docs/` | The handbook as web pages: the front page (`index.html`, with the loop, the quickstart and the limits), the learner's mental model and one suggested change (`model.html`), the learner's points and questions with sourced answers (`questions.html`), the parameters and the three kept runs (`evidence.html`), the glossary, and its style sheet. The pages use the style sheets of the Block 1 handbook. |
| `scripts/` | The script and its helper: [`agent_loop.py`](scripts/agent_loop.py) and [`run.sh`](scripts/run.sh). |

`scripts/agent_loop.py` reproduces the course's own published example code, with the learner's small changes. It is the course provider's code and is not covered by the Apache License 2.0 or CC BY 4.0 of this repository: the header of the file says so, and so does the NOTICE file at the root. The Runs and parameters page also lists it, so that the handbook stays readable if the course changes.

Read the [handbook as a web page](https://critical-zero-trust.github.io/woodshop/learning/2026-12-agent-engineering/lessons/2026-12-lesson04/docs/index.html).

## Run it yourself

1. Set up the environment: [Block 1 handbook, section 3, part A, steps 1 to 4](https://critical-zero-trust.github.io/woodshop/learning/2026-12-agent-engineering/lessons/2026-12-block01/docs/index.html#section-3-part-a) (clone the repository, have Python 3.13, run the Block 1 `scripts/setup_venv.sh`, set `ANTHROPIC_API_KEY`).
2. In the same terminal (so the key from step 4 is still set), from the Block 1 lesson folder where part A left you: `cd ../2026-12-lesson04/`, then `scripts/run.sh`. It runs `scripts/agent_loop.py` with the Python 3.13 virtual environment that step 3 made in the Block 1 lesson folder, and refuses any other Python. If your clone does not keep the execute bit, use `bash scripts/run.sh`.

The script makes paid requests. A working run prints `Stop reason: tool_use`, the tool call, `Stop reason: end_turn` and an answer. If `ANTHROPIC_API_KEY` is not set (or is empty) in this terminal (a new terminal window does not have it), the script stops with a long traceback ending in `TypeError: "Could not resolve authentication method. ..."` and exit code 1: export the key in this terminal and run it again. If a key is set but wrong, the traceback ends in a line that starts `anthropic.AuthenticationError: 401`, and the rest of the line depends on the value (for example `invalid x-api-key` for a made-up value shaped like a key, `Invalid bearer token` for the unchanged `your-key-here`); the exit code is 1. Nobody has yet run the published script or `run.sh` from a clone of this repository with a real key; they were tested offline against a stand-in for the `anthropic` package, which sends no request. Since then `scripts/agent_loop.py` was also run directly with the real package and no key or a made-up key, to see the errors described above; no real key was used.

## Limits

This is learning material, not a tested design. Every property the handbook lists is marked unproven: there is no negative control, and the three kept runs are one failed run and two that completed one tool call with a fixed fake weather lookup. The script is essentially the course's own; the tool is a fake weather lookup; reaching the cap of 10 turns ends the script silently; it does not print token usage. The run tool that kept the runs is not published. Times of day, the day in run ids, the interpreter line and one commit id are left out of the pages, and run ids are shown as `agent-loop-1` to `agent-loop-3`. The learner's points and questions are quoted with their spelling unchanged; answers marked "partly" rest in part on judgment or on something not tested.
