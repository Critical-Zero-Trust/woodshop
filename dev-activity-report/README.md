# Development Activity Report

A weekly report on how much was built with Claude Code, how long it took and what it used, with the scripts that make it.

| What | Where |
|---|---|
| The report for week 268 (Dec 14 to Dec 20, 2026) | [read it as a web page](https://critical-zero-trust.github.io/woodshop/dev-activity-report/index.html) |
| How every figure is obtained and calculated | [read the method as a web page](https://critical-zero-trust.github.io/woodshop/dev-activity-report/tool/docs/methodology.html) |
| The scripts | [`tool/`](tool/) |

Both pages are single files without scripts. They also open from disk.

The report is one snapshot of a private weekly report. The breakdowns by day, project, repository and pull request, the cost of the same
work done by people, and the tables by month and year are left out. The method page and the scripts still describe and make them. Any repository
name would be replaced by a neutral label, and the data behind the report is not published. You can check the method and the code here, but not
the numbers.

## Run it on your own data

You need Python 3.9 or later and git. The [GitHub command line tool](https://cli.github.com/) (`gh`), signed in, adds pull requests, issues and
lines of code. There is nothing to install. The scripts were written and used on macOS. They do not start on Windows.

1. Go to the scripts: `cd tool`
2. Create `config.private.json` with your own values. It is laid over `config.json`, so list only what differs:

   ```json
   {
     "timezone": "Europe/Berlin",
     "out": "~/usage-report-data",
     "week_numbering": {"first_week": "2026-W01"},
     "first_week_default": "2026-W10",
     "history": {"start_month": "2026-01"},
     "project_rules": [{"contains": "my-app", "name": "My app"}],
     "code_repos": {"owner": "your-github-login", "owner_author_regex": "your-github-login|Your Name"}
   }
   ```

   - `first_week` is week 1 of your numbering: the calendar week of your first work. Set it once and keep it. No week before it is reported, also when `start_month` begins earlier.
     `history` warns when your earliest commit is in another week: correct it then, before you use a report, and run `backfill`, which writes every report again with its new number.
   - `first_week_default` is the first week you have transcripts for: `backfill` starts there.
   - `start_month` is the first month of the history before your transcripts.

   The other values in `config.json` are the ones the published report used, work rates included. Read them before you trust a result.
3. Make the report for the last complete week: `python3 usage_report.py run`. Without GitHub: `python3 usage_report.py run --no-github`
4. Open `reports/<week>.html` in the output folder.

| Command | What it does |
|---|---|
| `run [--week 2026-W51] [--no-github]` | One week, plus any missing week of the last four |
| `backfill [--from WEEK] [--to WEEK]` | Every week from `first_week_default` on that has transcripts |
| `history` | The time before your first transcripts, from git and GitHub (needs `gh`) |
| `import-copilot --path DIR --label NAME` | Reads VS Code Copilot chat history for request times |
| `render-public --week WEEK --to DIR` | A page without names or working times, or a refusal that says why. Needs `labels.json` |
| `save-data --dest DIR` | Copies the results to another folder. They hold private names |
| `save-data --pull-request DIR` | Saves them to GitHub from the checkout in `DIR`: pushes a branch and opens a pull request |
| `methodology` | Writes the method page again from `config.json` |
| `privacy-scan` | Looks for e-mail addresses and home folders in the output. Ends with 1 when it finds any |
| `python3 -m unittest discover -s tests` | The tests; all test data is made up |

A run ends with 0 when all went well, 2 when it refused and wrote nothing, and 3 when it wrote a report with something missing.

## What it reads and where it goes

- It reads Claude Code transcripts in the `projects` folder of `~/.claude`, or in the folders you list in `sources`. They hold your prompts, which are not kept. It keeps
  counts, times, token numbers, and the names of models, tools and the projects in your rules. With `gh` it also keeps repository names, pull
  request titles and file paths.
- With `gh`, it reads your pull requests, issues and billing from GitHub, and makes read-only copies of your repositories in the output folder.
- `rates --refresh` reads public rates from the GSA price list. Nothing is uploaded, except by `save-data --pull-request`, which you start
  yourself. The files it pushes hold repository names, pull request titles, file paths and your settings, so it refuses unless GitHub says the
  repository is private. It leaves merging to you, unless you set `save_data.auto_merge` to `true`.
- `import-copilot` keeps copies of chat files, with prompts, in `history/private/` in the output folder. Never publish that folder.
- The output folder is readable by your user only. The private page and the stored data name your repositories. Only the page from `render-public` is meant for others. Read it before you publish it.

## Limits

- Hands-on hours are an estimate from assumed typing and reading speeds. Equivalent hours use assumed work rates that nobody has validated. Quote the
  range, not the single figure.
- Lines of code count size, not value.
- List-price cost is tokens times public prices. It is not a bill.
- The scripts are one person's tool, shared as they are. They have not been hardened: do not run them on data you do not trust.

The licence is at the root of this repository: Apache License 2.0 for the code, CC BY 4.0 for the text.
