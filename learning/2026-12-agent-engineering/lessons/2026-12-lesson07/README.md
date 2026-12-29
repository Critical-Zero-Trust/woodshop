# Lesson 7 handbook: built-in tools

A written record of lesson 7 of the December 2026 agent-engineering plan: two of the vendor's server tools, web search and code execution, which Anthropic runs for you inside the API, and what your program has to do when one of them fails (the failure arrives inside a reply that looks successful, with HTTP status 200). It says what the runs showed on a cheap model, gives a grade function that decides pass or fail from the reply object alone, and an offline check that the grade can fail. It also lists the wrong ideas the writer (an AI agent) held or that the lesson text invites, and defines the words it uses.

## Who is who

The owner, the learner and the author of this repository are one person. The **writer** is the AI agent (Claude) that wrote the pages and the scripts with the owner. A **critic pass** is another agent that reads the pages with no earlier context and follows them from a fresh copy. Of the thirteen runs named on the pages, the owner made six (`lesson7-search-dec26`, `lesson7-code-dec26`, `lesson7-search`, `lesson7-code`, `lesson7-search-v2` and `lesson7-code-v2`); the AI agent that wrote the pages made the other seven, with the owner's API key. The owner gave no notes or questions for lesson 7, so the page "What the writer got wrong" lists mistakes the writer made or that the lesson text invites, not the owner's.

## What is in this folder

| Folder or file | What it holds |
|---|---|
| `docs/` | The handbook as web pages: how to do the lesson (`index.html`), the sequence diagrams (`system.html`), the production patterns (`ov1.html`), the wrong ideas the writer held (`wrong.html`, tab "What the writer got wrong"), the glossary, and its style sheet. The pages use the style sheets of the Block 1 handbook. There is no questions page: the owner gave no questions for this lesson. |
| `scripts/` | The lesson script [`server_tools.py`](scripts/server_tools.py) (one request with a server tool, then a line `GRADE: PASS` or `GRADE: FAIL - <reason>`, exit code 0 or 1) and the offline check of its grade [`check_grader.py`](scripts/check_grader.py) (fifty-eight canned replies, no request, no key). |

Read the [handbook as a web page](https://critical-zero-trust.github.io/woodshop/learning/2026-12-agent-engineering/lessons/2026-12-lesson07/docs/index.html).

## Run it yourself

This lesson has its own setup, written in the handbook's "Set up" section; it does not use the Block 1 virtual environment. In short, from a terminal on a Mac:

1. `git clone https://github.com/Critical-Zero-Trust/woodshop.git`, then `cd woodshop`.
2. Make a Python 3.13 environment with the pinned package: `python3.13 -m venv --clear ~/VENV`, then `~/VENV/bin/python -m pip install anthropic==2.22.0`. (`--clear` empties an environment that already exists at that path; pick another path if it holds something you want to keep.)
3. The check that costs nothing: `~/VENV/bin/python learning/2026-12-agent-engineering/lessons/2026-12-lesson07/scripts/check_grader.py`. It needs the package and no key, and ends with `negative control: OK` and exit code 0 when every grade is as expected.
4. The two paid runs need your own `ANTHROPIC_API_KEY` (use a workspace with a spend limit): `~/VENV/bin/python learning/2026-12-agent-engineering/lessons/2026-12-lesson07/scripts/server_tools.py search`, and the same with `code` at the end. A passing search costs about 1.4 US cents and a code run under 0.1 cent at list prices (the handbook's Step 4 does the arithmetic). A search can fail with `invalid_tool_input`; the handbook shows runs that did and says what to do.

## What you can and cannot run

- You can run `check_grader.py` (offline, no key) and `server_tools.py search` and `server_tools.py code` (paid, your own key).
- The handbook's commands were written for the author's working repository and changed for this one: they name the script paths of this repository and run the script directly. The lesson's runs were made through a run tool that kept the command, a copy of the script and the output of each run; that tool is not published, so you do not get it, and the run folders it kept are not published either. The pages name those runs and do not link them. Where a page shows a `diff` of a saved copy of the script, you cannot repeat it; the page's text and the output it quotes are the record.
- The two runs of 26 December have `-dec26` added to their names on the pages, so that they are not confused with the two runs of 28 December that have the same names. The times of day in the author's run names are left out of the pages.

## Course code

`scripts/server_tools.py`, and the listings of its lines on the handbook's pages, are adapted from the example in the course lesson "Built-in tools" of Claude Platform 101 (https://academy.claude.com/courses/claude-platform-101/built-in-tools): the request that gives the model the web search tool or the code execution tool is the course's example. The additions are the learner's: the prompt wording for the code mode ("Use the code execution tool to"), the printing of each reply block with the error code or the number of results of a search, the grade function with its rules, the `GRADE:` line and the exit code. The course's code in the script is the course provider's, as published in the course; it is not covered by this repository's licences, and the NOTICE file at the root says so. The script's own header does not say so (it is the author's file as it was run, and this release does not change it); this README, the NOTICE file and the release record do. `scripts/check_grader.py` is the learner's own and tests the grade function offline.

## Limits

This is learning material, not a tested design, and the code is learning code, not hardened. Every figure comes from single runs on a cheap model (`claude-haiku-5-5`); the lesson's own model was not run, so what it does is unproven. Only the failed-search and no-tool cases of the grade's offline check match failures seen in real runs; the other cases were built from a reviewer's findings and the writer's additions. No search run on the pages is of the current script; the pages say that a clean-context reader's repeat of a search passed, and do not show it. The runs on the pages were made partly by the owner and partly by the AI agent that wrote the pages (see Who is who), with the author's own run tool and key. Nobody has run the published scripts from a `git clone` of this repository, and the Set up 1 clone step was not tested before publication (the steps were written for the author's private working repository and changed for this one). On 29 December 2026 two clean-context critics each followed Set up 2 and 3 from a copy of the staged release tree, ran `check_grader.py` offline (`negative control: OK`, the output the handbook shows) and ran `server_tools.py search` and `server_tools.py code` once each with a real key from that copy: all four runs printed `GRADE: PASS`. The public version of the pages was read by those two critics (the private version had seven earlier rounds). The first found 18 faults in the text, which were fixed; the second passed the fixed pages with no blocking findings (3 major and 10 minor findings, all about the text); the text fixes made after that were checked by a comparison with the tree it passed, and were not read again by a critic afterwards. The pages link the vendor's documentation and the course; the production patterns (`ov1.html`) are designs, none was built or run.
