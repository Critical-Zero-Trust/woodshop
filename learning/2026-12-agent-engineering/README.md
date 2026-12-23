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

## Limits

- The figures are approximate. The document's own "Method and limits" section says how they were made.
- It was written by Claude for the owner. In these pages "the owner" and "the learner" are the same person: the author of this repository.
- The plan and its targets are proposals. It does not report which of them were met.
- The Block 1 handbook's scripts are in this repository (the lesson's `scripts/` folder) and its quickstart can be run from a clone; the run tool `runkit` that made the saved run kits is not published. The Block 1 and Lesson 4 handbooks link to each other. The Lesson 4 script `agent_loop.py` is a published file in that lesson's `scripts/` folder; it reproduces the course's example code and is the course provider's (see NOTICE). It has not been run from a clone with a real key. Values that were saved but are left out of its pages (times of day, the day in file names and run ids, the interpreter line of the run kits, commit ids) are marked "omitted" in the Block 1 pages (the Lesson 4 pages say what is left out in a note on their Runs and parameters page); "not recorded" means the value was never saved. The pages and scripts use Python 3.13.
