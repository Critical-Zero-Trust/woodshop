"""Lesson 8: Skills. Usage:
    python skills_lesson.py upload                   upload ./status-report-skill, print the skill id
    python skills_lesson.py run SKILL_ID [MODEL]     attach the skill, generate the report, grade it
    python skills_lesson.py run none [MODEL]         same request with NO skill (negative control)
    python skills_lesson.py list                     list your custom skills
    python skills_lesson.py delete SKILL_ID          delete a custom skill (cleanup)

The key is read from the environment variable ANTHROPIC_API_KEY; a missing key or id prints a message and exits 2.
Every valid command (with its id, where one is needed) prints the Python and anthropic versions first, then what it did and how many items it found. `run` ends with one line,
GRADE: PASS or GRADE: FAIL - <reason>; exit code 0 on PASS, 1 on FAIL, 2 on an API, usage or key error.
"""
import os
import re
import sys

MARKER = "Report format: status-report-skill v1"
LOG = """09:12 Refactored proposal sidebar
10:45 Kickoff meeting with Riverside Pavilion stakeholders
14:02 Added fact-check route
15:30 Waiting on legal review of MSA"""
PROMPT = ("Use the status-report-skill skill to generate the daily status report from this activity log. "
          "If the skill is not available, say so.\n\n" + LOG)
# Each entry the report must carry: (time, the log's own text for that time, compared in lower case).
DONE = [("09:12", "refactored proposal sidebar"),
        ("10:45", "kickoff meeting with riverside pavilion stakeholders"),
        ("14:02", "added fact-check route")]
BLOCKED = [("15:30", "waiting on legal review of msa")]
HEAD_RE = re.compile(r"^[\W_]*(?:\d+(?:[.)]|\s)[\W_]*)?(Done|Blockers|Summary)[\W_]*$", re.I)
RULE_RE = re.compile(r"^[\s\-*_=|:]{3,}$")  # a lone --- or a table's |---|---| line
TABLE_HEAD = {"time", "item", "entry", "task", "status", "description"}
TIME_RE = re.compile(r"(?<![\d:])(\d{1,2}):(\d\d)(?![\d:])")
NEGATED = re.compile(r"~|cancel|no longer|not done", re.I)
BULLET_RE = re.compile(r"^[\s>]*(?:[-+*\u2022\u2013\u2014\u25e6]|[^\W_]{1,2}[.)])\s")
STOP_RE = re.compile(r"[.!?]+[\"')\]\u201d\u2019*_]*(?:\s+|$)")


def entry_text(line, time):
    """The line without its bullet, table bars, bold marks and time, in lower case, spaces collapsed."""
    t = BULLET_RE.sub("", line, count=1)
    t = TIME_RE.sub(" ", t, count=1)
    t = re.sub(r"[\u2010-\u2015]", "-", t).lower()
    t = re.sub(r"[^\w \-]", " ", t)
    return re.sub(r"\s+", " ", t).strip(" -")


def is_scaffold(line):
    """Lines that are only layout: a lone rule, a table separator or a table header row."""
    if RULE_RE.match(line.strip()):
        return True
    if line.lstrip().startswith("|") and not re.search(r"[\d~]", line):
        words = re.findall(r"[^\W\d_]+", line.lower())
        return bool(words) and all(w in TABLE_HEAD for w in words)
    return False


def count_sentences(lines):
    """Count stop marks (. ! ?) followed by a space or the end; no list of abbreviations. 'etc.' and 'No.' count."""
    text = " ".join(l.strip() for l in lines)
    if not text or not re.search(r"[.!?][\"')\]\u201d\u2019*_]*$", text):
        return None  # does not end with a stop
    return len([p for p in STOP_RE.split(text) if re.search(r"\w", p)])


def check_section(lines, expected, name):
    """Return a reason string, or None. Each non-layout line must be exactly one expected entry (the log's own
    text, one time, nothing else), each entry once."""
    used = [0] * len(expected)
    for l in lines:
        if is_scaffold(l):
            continue
        times = ["%02d:%s" % (int(h), m) for h, m in TIME_RE.findall(l)]
        if len(times) != 1:
            return f"under {name}, a line holds {len(times)} times, not one: {l.strip()[:60]!r}"
        if NEGATED.search(l):
            return f"under {name}, a line is struck through or negated: {l.strip()[:60]!r}"
        hits = [i for i, (t, text) in enumerate(expected) if t == times[0] and entry_text(l, t) == text]
        if len(hits) != 1:
            return f"under {name}, this line is not the log's text for its time: {l.strip()[:60]!r}"
        used[hits[0]] += 1
    for (time, _), n in zip(expected, used):
        if n != 1:
            return f"{time} is listed {n} time(s) under {name}, not once"
    return None


def final_text(responses):
    """The model's answer: the text of every response and block, in order, joined with a space (so a report split
    over a pause_turn is whole); if any tool block exists, only the text after the LAST tool block. Text before it
    (narration) is dropped; text between the last tool block and the report is not."""
    blocks = [b for r in responses for b in r.content]
    tool = [i for i, b in enumerate(blocks) if b.type == "server_tool_use" or b.type.endswith("_tool_result")]
    blocks = blocks[(tool[-1] + 1 if tool else 0):]
    return " ".join(b.text for b in blocks if b.type == "text")


def summary_problem(lines):
    for l in lines:
        if l.lstrip().startswith("#") or "|" in l or re.match(r"^\s*<h\d", l, re.I) or BULLET_RE.match(l) \
                or re.match(r"^\s*(\*\*|__)[^*_]*(\*\*|__)[:]?\s*$", l):
            return f"the Summary holds a heading, bullet or table line: {l.strip()[:40]!r}"
    return None


def grade_text(text):
    """Return (ok, reason). Deterministic; reads only the text. It checks the shape and that each entry is the log's
    own text for its time. It does NOT check that the summary is true, only that it is two sentences of plain text."""
    lines = [l for l in text.splitlines() if l.strip() and not RULE_RE.match(l.strip())]
    if not lines:
        return False, "empty reply"
    if lines[0].strip(" \t*_`#>.") != MARKER:
        return False, "first line is not the skill's marker line (skill not read, or not followed)"
    if sum(MARKER in l for l in lines) != 1:
        return False, "the marker line appears more than once"
    heads = [(i, HEAD_RE.match(l).group(1).title()) for i, l in enumerate(lines) if HEAD_RE.match(l)]
    names = [h for _, h in heads]
    if names != ["Done", "Blockers", "Summary"]:
        return False, f"section headings are {names}, not ['Done', 'Blockers', 'Summary'] once each, in order"
    d, b, s = (i for i, _ in heads)
    if d != 1:
        return False, "there is text between the marker line and the Done heading"
    why = check_section(lines[d + 1:b], DONE, "Done") or check_section(lines[b + 1:s], BLOCKED, "Blockers")
    if why:
        return False, why
    raw = text.splitlines()
    last = max(i for i, l in enumerate(raw) if HEAD_RE.match(l))
    why = summary_problem([l for l in raw[last + 1:] if l.strip() and ("|" in l or not RULE_RE.match(l.strip()))])
    if why:
        return False, why
    n = count_sentences(lines[s + 1:])
    if n is None:
        return False, "the Summary does not end with a full stop, ! or ?"
    if n != 2:
        return False, f"Summary has {n} sentence(s), not 2"
    return True, "marker line once and first, three headings in order, the log's own text under Done and Blockers, two sentences counted under Summary"


def versions():
    from importlib import metadata
    try:
        sdk = metadata.version("anthropic")
    except metadata.PackageNotFoundError:
        sdk = "not installed"
    return f"python {sys.version.split()[0]} | anthropic {sdk}"


def usage_error(msg):
    print(msg)
    print(__doc__.split("\n\n")[0])
    return 2


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    need_id = cmd in ("run", "delete")
    if cmd not in ("upload", "list", "delete", "run"):
        return usage_error("unknown or missing command")
    if need_id and (len(sys.argv) < 3 or not sys.argv[2]):
        return usage_error(f"{cmd} needs an id (for run, a skill id or the word none)")
    print(versions())
    if not os.environ.get("ANTHROPIC_API_KEY"):  # only whether it is set; the value is never printed
        print("ANTHROPIC_API_KEY is not set in this terminal. Set it (see the how-to page) and run again.")
        return 2
    import anthropic
    client = anthropic.Anthropic()  # key from $ANTHROPIC_API_KEY
    try:
        if cmd == "upload":
            from anthropic.lib import files_from_dir
            here = os.path.dirname(os.path.abspath(__file__))
            skill = client.skills.create(display_name="Status Report Generator (lesson 8)",
                                         files=files_from_dir(os.path.join(here, "status-report-skill")))
            print("created skill id:", skill.id)
            print("latest version id:", getattr(skill, "latest_version_id", None))
            return 0
        if cmd == "list":
            items = list(client.skills.list(source="custom"))
            print(f"custom skills found: {len(items)}")
            for s in items:
                print(" ", s.id, "|", s.display_name)
            return 0
        if cmd == "delete":
            client.skills.delete(skill_id=sys.argv[2])
            print("deleted", sys.argv[2])
            return 0
        skill_id = sys.argv[2]
        model = sys.argv[3] if len(sys.argv) > 3 else "claude-haiku-5-5"
        kwargs = {}
        if skill_id != "none":
            kwargs["container"] = {"skills": [{"type": "custom", "skill_id": skill_id, "version": "latest"}]}
        tools = [{"type": "code_execution_20250825", "name": "code_execution"}]
        messages = [{"role": "user", "content": PROMPT}]
        response = client.messages.create(model=model, max_tokens=4096, tools=tools, messages=messages, **kwargs)
        responses = [response]
        for _ in range(5):  # a long skill run can pause; pass the reply back as it is
            if response.stop_reason != "pause_turn":
                break
            messages.append({"role": "assistant", "content": response.content})
            if getattr(response, "container", None):
                kwargs["container"] = {**kwargs.get("container", {}), "id": response.container.id}
            response = client.messages.create(model=model, max_tokens=4096, tools=tools, messages=messages, **kwargs)
            responses.append(response)
        print("model:", model, "| skill:", skill_id)
        print("blocks:", [b.type for r in responses for b in r.content])
        print("stop_reason:", response.stop_reason)
        print("usage:", response.usage)
        text = final_text(responses)
        print("----- reply text -----")
        print(text)
        print("----- end -----")
        ok, reason = grade_text(text)
        if response.stop_reason != "end_turn":
            ok, reason = False, f"stop_reason is {response.stop_reason}, not end_turn"
        print("GRADE: PASS" if ok else "GRADE: FAIL - " + reason)
        return 0 if ok else 1
    except anthropic.APIStatusError as e:
        print(f"API ERROR {e.status_code}: {e.message}")
        return 2
    except anthropic.APIConnectionError as e:
        print(f"CONNECTION ERROR: {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
