# Agent engineering, December 2026

## Goal

Become better at engineering agent systems, with the work aimed at weaknesses measured in six months of the
owner's own Claude Code usage.

## The plan page

The plan is one document: [Claude Code usage analysis and updated training plan](https://critical-zero-trust.github.io/woodshop/learning/2026-12-agent-engineering/training-plan-and-usage-analysis.html).
It holds the usage analysis (volume, delegation, tools, strengths, weaknesses) and the six-day training
plan. Private names in it are replaced by stand-ins such as "Project A".

## Block 1 handbook

The [Block 1 handbook](https://critical-zero-trust.github.io/woodshop/learning/2026-12-agent-engineering/lessons/2026-12-block01/docs/index.html) is a written record of lesson 1 of block 1: building a worker that calls the Claude API on a cheap model, what was observed in the first runs, which properties are still unproven, and the saved run evidence.
The handbook's own pages say what was and was not tested.

## Lesson 4 handbook

The [Lesson 4 handbook](https://critical-zero-trust.github.io/woodshop/learning/2026-12-agent-engineering/lessons/2026-12-lesson04/docs/index.html) is a written record of lesson 4: the agent loop, in which your code sends a request, runs the tool the model asked for, sends the result back and repeats. It holds the learner's mental model with one suggested change, the learner's points and questions with sourced answers, three kept runs (one failed, two completed a tool call) and the glossary. Every property it lists is marked unproven.

## Lesson 5 handbook

The [Lesson 5 handbook](https://critical-zero-trust.github.io/woodshop/learning/2026-12-agent-engineering/lessons/2026-12-lesson05/docs/index.html) is a written record of lesson 5, what is tool use: a tool is a function you define and expose to the model, and your code runs it. It works through one example, a tire-grip calculation reached by a tool runner program and by a Model Context Protocol server, with the scripts, the learner's points and questions, what the learner got wrong and the production patterns. It marks each of the learner's questions as answered or partly answered and says what was not run.

## Lesson 6 handbook

The [Lesson 6 handbook](https://critical-zero-trust.github.io/woodshop/learning/2026-12-agent-engineering/lessons/2026-12-lesson06/docs/index.html) is a written record of lesson 6, what is thinking: adaptive thinking, effort levels and the token ceiling, on one question with a made-up tire tool and a cheap model. It holds the kept single runs (including runs that were cut off), the scripts, the learner's points and questions and the production patterns. Its script `road_trip.py` adapts the course's example (see NOTICE).

## Lesson 7 handbook

The [Lesson 7 handbook](https://critical-zero-trust.github.io/woodshop/learning/2026-12-agent-engineering/lessons/2026-12-lesson07/docs/index.html) is a written record of lesson 7, built-in tools: the web search and code execution tools that Anthropic runs inside the API, what a failed one looks like (HTTP 200, a fluent answer, and in the first script version exit code 0; the current script exits 1), a grade function that reads the reply object and a negative control that shows it can fail. It holds the runs on a cheap model (including searches that failed), the two scripts, the production patterns and the wrong ideas. Its script `server_tools.py` adapts the course's example (see NOTICE). It has its own setup (a Python 3.13 environment with `anthropic==2.22.0`) and does not use the Block 1 environment.

## Lesson 8 handbook

The [Lesson 8 handbook](https://critical-zero-trust.github.io/woodshop/learning/2026-12-agent-engineering/lessons/2026-12-lesson08/docs/index.html) is a written record of lesson 8, skills: a skill (a folder holding a `SKILL.md` file) uploaded to the Claude API with your own key and attached to one request through the `container` parameter of the code execution tool, the report it produces on a cheap model with the skill and without it, a grade function that decides pass or fail from the text of the reply alone (a marker line the skill asks for, three headings, each log entry with its time, a two-sentence summary) and an offline check of 362 cases (359 when run from a clone, where three cases are skipped because the two run folders they read are not published) that shows the grade can fail. It describes the runs, the scripts, the production patterns, the cost as a best guess and the wrong ideas. Its skill file, sample log and script `skills_lesson.py` follow the course's example for attaching a skill, in part (NOTICE says which parts are the course's). It has its own setup (a Python 3.13 environment with `anthropic==2.22.0`) and does not use the Block 1 environment.

## Totals lesson handbook

The [totals() lesson handbook](https://critical-zero-trust.github.io/woodshop/learning/2026-12-agent-engineering/lessons/2026-12-totals/docs/index.html) is a written record of a small lesson: write the function that folds the usage records of a run into tokens, seconds, turns and cost, and prove it with a grader that can fail. **It contains the answer**: the reference answer, twenty-seven wrong answers and the review cards are published. It needs only Python 3.13.

## Limits

- The figures are approximate. The document's own "Method and limits" section says how they were made.
- It was written by Claude for the owner. In these pages "the owner" and "the learner" are the same person: the author of this repository.
- The plan and its targets are proposals. It does not report which of them were met.
- The Block 1 handbook's scripts are in this repository (the lesson's `scripts/` folder) and its quickstart can be run from a clone; the run tool `runkit` that made the saved run kits is not published. The Block 1 handbook and the handbooks of lessons 4, 5, 6 and the totals() lesson link to each other where they refer to one another. The Lesson 4 script `agent_loop.py` is a published file in that lesson's `scripts/` folder; it reproduces the course's example code and is the course provider's (see NOTICE). It has not been run from a clone with a real key. Values that were saved but are left out of its pages (times of day, the day in file names and run ids, the interpreter line of the run kits, commit ids) are marked "omitted" in the Block 1 pages (the Lesson 4 pages say what is left out in a note on their Runs and parameters page); "not recorded" means the value was never saved. The pages and scripts use Python 3.13.
- The Lesson 5, Lesson 6 and totals() handbooks follow the same conventions: their scripts are real files in each lesson's `scripts/` folder, Python 3.13 only, and the quickstarts run from a clone with the Block 1 environment where they need one. They have not been run from a clone with a real key. The kept runs were made with the author's own run tool, which is not published, and are shown as their names without the time part. The Lesson 5 handbook names MCP protocol versions that are written like dates; they are not dates of events. The Lesson 5 and Lesson 6 production-patterns pages take one statement (pattern i) from a vendor community article that the page does not name or link; it has not been checked against the vendor's admin guide. The Totals pages refer to a worker lesson that is not published here.
- The Lesson 7 handbook is run differently from lessons 5 and 6: it has its own setup (a Python 3.13 environment at `~/VENV` with `anthropic==2.22.0`; the Block 1 environment is not used), its offline check `check_grader.py` needs the package and no key, and its two paid runs need your own key. None of its scripts has been run from a `git clone` of this repository; on 29 December 2026 two clean-context critics each ran `check_grader.py` offline and both paid scripts once each with a real key (all four runs `GRADE: PASS`) from a copy of the staged release tree. The runs on its pages were made partly by the owner and partly by the AI agent that wrote the pages (the lesson 7 README says which), with the author's own run tool, which is not published, and the run folders are not published either; the pages name the runs without the time part (the two runs of 26 December carry `-dec26`) and do not link them. Where a page shows a `diff` against a saved copy of the script, a reader cannot repeat it. The page's clone and setup steps were written for this repository after the lesson was made; those critics followed Set up 2 and 3 from the copy, and the clone step (Set up 1) has not been tested.
- The Lesson 8 handbook is run like lesson 7: it has its own setup (a Python 3.13 environment at `~/VENV` with `anthropic==2.22.0`; the Block 1 environment is not used), its offline check `check_grader.py` needs the package and no key, and its steps that use the API (`upload`, `run <skill id>`, `run none`, `list` and `delete`) need your own key (only the two `run` commands call the model and are billed) and put a skill into the workspace of that key (the handbook says how to delete it). None of its scripts has been run from a `git clone` of this repository; the offline check was run from a copy of the staged release tree (see the release record). The recorded runs on its pages are the owner's three live runs (upload, run with the skill, run with no skill), the offline check runs made by the AI agent that wrote the pages, and the critic records. The live runs and the offline check runs were made with the author's own run tool; the critic records were written by hand, not made with that tool. The tool and the run folders are not published; the pages name the runs without the date and the time of day and do not link them. The three recorded live runs used an earlier version of the script and of the grade than the published ones; the page says so and names six later runs with the current script that it does not show. Where a page shows a saved copy of a script or a `RUN.md`, a reader cannot repeat it. The page's clone and setup steps were written for this repository after the lesson was made, and the clone step (Set up 1) has not been tested.
