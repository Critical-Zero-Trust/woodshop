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

## Limits

- The figures are approximate. The document's own "Method and limits" section says how they were made.
- It was written by Claude for the owner. In these pages "the owner" and "the learner" are the same person: the author of this repository.
- The plan and its targets are proposals. It does not report which of them were met.
- The Block 1 handbook's scripts are in this repository (the lesson's `scripts/` folder) and its quickstart can be run from a clone; the run tool `runkit` that made the saved run kits is not published. It also mentions a lesson 4 handbook that is not published. Values that were saved but are left out of its pages (times of day, the day in file names and run ids, one commit id) are marked "omitted"; "not recorded" means the value was never saved. The pages and scripts use Python 3.13.
