"""Lesson 7: two Anthropic server tools. Usage: python server_tools.py search|code [MODEL]

Prints every reply block, then one line: GRADE: PASS or GRADE: FAIL - <reason>. Exit code 0 on PASS, 1 on FAIL.
"""
import re
import sys


NUM_RE = re.compile(r"(?<![\w.,-])-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?(?![\w]|[.,]\d)")
SD_OK = (2.8723, 3.0277)  # population and sample SD of 1..10 to 4 places


def _final_text_ok(response):
    last = response.content[-1] if response.content else None
    return last is not None and last.type == "text" and bool(last.text.strip())


def _stdout_problem(stdout):
    """None if stdout holds the number 5.5 and a number that is 2.8723 or 3.0277 to 4 places; else the reason.
    Labels are not read: only the set of numbers printed counts."""
    nums = [float(t) for t in NUM_RE.findall(stdout)]
    if not any(v == 5.5 for v in nums):
        return "stdout has no number equal to 5.5 (the mean)"
    if not any(abs(v - sd) < 5e-5 for v in nums for sd in SD_OK):
        return "stdout has no number that is 2.8723 or 3.0277 to four places (the standard deviation)"
    return None


def grade(mode, response):
    """Return (ok, reason). Deterministic, reads only the response object."""
    blocks = response.content
    if mode == "search":
        results = [b for b in blocks if b.type == "web_search_tool_result"]
        if not results:
            return False, "no web_search_tool_result block (tool not used)"
        lists = [b for b in results if isinstance(b.content, list)]
        if not lists:
            codes = sorted({getattr(b.content, "error_code", "unknown") for b in results})
            return False, "all searches failed: " + ", ".join(codes)
        good = [b for b in lists if len(b.content) > 0]
        if not good:
            return False, "every search result list is empty"
        stu = getattr(response.usage, "server_tool_use", None)
        if (getattr(stu, "web_search_requests", 0) or 0) < 1:
            return False, "web_search_requests is 0"
        if response.stop_reason != "end_turn":
            return False, f"stop_reason is {response.stop_reason}, not end_turn"
        if not _final_text_ok(response):
            return False, "last block is not a non-empty text block (no answer after the search)"
        return True, f"{len(good)} non-empty result list(s), web_search_requests={stu.web_search_requests}, end_turn, final text"
    results = [b for b in blocks if b.type == "bash_code_execution_tool_result"]
    if not results:
        if any(b.type == "code_execution_tool_result" for b in blocks):
            return False, ("result block type is code_execution_tool_result, "
                           "not the bash_code_execution_tool_result the grade reads")
        return False, "tool not used (no code execution result block)"
    ran = [b for b in results if hasattr(b.content, "return_code")]
    if not ran:
        codes = sorted({getattr(b.content, "error_code", "unknown") for b in results})
        return False, "code execution returned an error: " + ", ".join(codes)
    zero = [b for b in ran if b.content.return_code == 0 and b.content.stdout.strip()]
    if not zero:
        return False, "no result with return_code 0 and non-empty stdout"
    problems = [_stdout_problem(b.content.stdout) for b in zero]
    if all(problems):
        return False, "no single return_code 0 block is right: " + problems[0]
    if response.stop_reason != "end_turn":
        return False, f"stop_reason is {response.stop_reason}, not end_turn"
    if not _final_text_ok(response):
        return False, "last block is not a non-empty text block (no answer after the run)"
    return True, "one block: return_code 0, a 5.5 and a 2.8723 or 3.0277 in stdout; end_turn; final text"


def main():
    import anthropic
    mode = sys.argv[1] if len(sys.argv) > 1 else "search"
    model = sys.argv[2] if len(sys.argv) > 2 else "claude-haiku-5-5"
    client = anthropic.Anthropic()  # key from $ANTHROPIC_API_KEY

    if mode == "search":
        tools = [{"type": "web_search_20260209", "name": "web_search"}]
        prompt = "What is Anthropic's latest model release? Answer in one sentence."
    else:
        tools = [{"type": "code_execution_20260120", "name": "code_execution"}]
        prompt = "Use the code execution tool to calculate the mean and standard deviation of [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]"

    response = client.messages.create(
        model=model, max_tokens=2048, tools=tools,
        messages=[{"role": "user", "content": prompt}],
    )

    print("model:", model, "mode:", mode)
    for block in response.content:
        print("block type:", block.type)
        if block.type == "web_search_tool_result":
            c = block.content
            print("  search result:", ("ERROR " + c.error_code) if hasattr(c, "error_code") else f"{len(c)} results")
        if block.type == "server_tool_use":
            print(f"  Tool call: {block.name} - {block.input}")
        elif block.type == "bash_code_execution_tool_result":
            c = block.content
            if hasattr(c, "stdout"):
                print(f"  stdout: {c.stdout}")
            else:
                print("  code execution ERROR", getattr(c, "error_code", "unknown"))
        elif block.type == "text":
            print(" ", block.text)
    print("stop_reason:", response.stop_reason)
    print("usage:", response.usage)
    ok, reason = grade(mode, response)
    print("GRADE: PASS" if ok else "GRADE: FAIL - " + reason)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
