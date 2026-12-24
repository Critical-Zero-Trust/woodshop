# Totals lesson handbook: price a run with totals()

A written record of a small lesson of the December 2026 agent-engineering plan: write the function `totals()`, which folds the usage records of a run of model requests into one dictionary (tokens, seconds, turns and cost), and prove it with a grader that can fail. The code needs only Python 3.13 and the standard library, and makes no request. **This folder contains the answer to the lesson:** the reference answer, twenty-seven wrong answers and the page that explains the grader are published here, so try the lesson on the main page first.

## What is in this folder

| Folder or file | What it holds |
|---|---|
| `docs/` | The handbook as web pages: how to do the lesson (`index.html`, with the reference answer after step 8), the sequence diagrams (`system.html`), the production patterns (`ov1.html`), the solution-development page with the review cards (`solution.html`, spoiler), the learner's points and questions (`questions.html`), what the learner got wrong (`wrong.html`), the glossary, and the style sheets. The pages use the font stand-in of the Block 1 handbook. |
| `scripts/` | The task [`totals_lesson.py`](scripts/totals_lesson.py) (a stub you write), the price table [`prices.py`](scripts/prices.py), the grader [`grade.py`](scripts/grade.py), the negative controls [`check_wrong.py`](scripts/check_wrong.py), [`stub/`](scripts/stub), the reference answer in [`reference/`](scripts/reference) and the twenty-seven wrong answers in [`wrong_solutions/`](scripts/wrong_solutions). |

Read the [handbook as a web page](https://critical-zero-trust.github.io/woodshop/learning/2026-12-agent-engineering/lessons/2026-12-totals/docs/index.html).

## Run it yourself

Needed: Python 3.13 and git, that is [Block 1 handbook, section 3, part A, steps 1 and 2](https://critical-zero-trust.github.io/woodshop/learning/2026-12-agent-engineering/lessons/2026-12-block01/docs/index.html#section-3-part-a) (clone the repository and have Python 3.13); steps 3 and 4 (the virtual environment and the key) are not needed. Then, from the clone, `cd learning/2026-12-agent-engineering/lessons/2026-12-totals/scripts` and follow the main page from step 2: `python3.13 -B grade.py` grades your `totals_lesson.py`, and `python3.13 -B check_wrong.py` shows that the grader fails the stub and every wrong answer.

## Course code

This lesson reproduces no course code. The figures in `prices.py` are fixed for the lesson. They are the same as the list prices for Claude Haiku 5.5 that the author read in December 2026; the cache rule is the lesson's own simplification. They are not a bill and may be out of date.

## Limits

This is learning material, not a tested design. The grader protects against honest mistakes only and is not a security boundary: its checks run the answer in child processes, nothing more. The handbook lists the known gaps. Its review cards record eight failed fresh-clone reviews and a ninth that passed, all in the author's private copy of the repository before this publication; the clone steps in this publication replace the private-repository steps. The run folders the page quotes were made with the author's own run tool, which is not published; the pages show the outputs. Times of day, the day in run ids, a commit id and the author's folder names are left out. The pseudo-random seed in `grade.py` is a number, not a date. The pages also refer to a worker lesson and its run folders that are not published in this repository; their statements about links, branches, history and the repository's access describe the author's private copy at the time of the reviews, and each page that mentions them says so.
