"""Negative control for server_tools.grade(): canned replies, no API call, no key needed.
Usage: python check_grader.py     Prints one line per case, then 'negative control: OK' if every grade was as expected.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from anthropic.types import Message  # noqa: E402
from server_tools import grade  # noqa: E402


def msg(blocks, stop="end_turn", searches=0):
    usage = {"input_tokens": 1, "output_tokens": 1,
             "server_tool_use": {"web_search_requests": searches, "web_fetch_requests": 0}}
    return Message.model_validate({"id": "msg_1", "type": "message", "role": "assistant", "model": "canned",
                                   "content": blocks, "stop_reason": stop, "stop_sequence": None, "usage": usage})


TEXT = {"type": "text", "text": "An answer."}
S_OK = {"type": "web_search_tool_result", "tool_use_id": "srvtoolu_1", "content": [
    {"type": "web_search_result", "url": "https://example.com", "title": "t", "encrypted_content": "x", "page_age": None}]}
S_EMPTY = {"type": "web_search_tool_result", "tool_use_id": "srvtoolu_1", "content": []}
S_ERR = {"type": "web_search_tool_result", "tool_use_id": "srvtoolu_1",
         "content": {"type": "web_search_tool_result_error", "error_code": "invalid_tool_input"}}


def code_result(stdout, rc=0):
    return {"type": "bash_code_execution_tool_result", "tool_use_id": "srvtoolu_1", "content": {
        "type": "bash_code_execution_result", "stdout": stdout, "stderr": "", "return_code": rc, "content": []}}


C_ERR = {"type": "bash_code_execution_tool_result", "tool_use_id": "srvtoolu_1",
         "content": {"type": "bash_code_execution_tool_result_error", "error_code": "unavailable"}}

GOOD_OUT = "mean 5.5\npopulation std 2.8722813\nsample std 3.0276503\n"
CASES = [
    ("good search", "search", msg([S_OK, TEXT], searches=1), True),
    ("all searches failed", "search", msg([S_ERR, S_ERR, TEXT], searches=0), False),
    ("web_search_requests 0", "search", msg([S_OK, TEXT], searches=0), False),
    ("search with empty result list", "search", msg([S_EMPTY, TEXT], searches=1), False),
    ("search ended pause_turn", "search", msg([S_OK, TEXT], stop="pause_turn", searches=1), False),
    ("search ended max_tokens", "search", msg([S_OK, TEXT], stop="max_tokens", searches=1), False),
    ("search with text only before the search", "search", msg([TEXT, S_OK], searches=1), False),
    ("search with blank final text", "search", msg([S_OK, {"type": "text", "text": "  "}], searches=1), False),
    ("good code", "code", msg([code_result(GOOD_OUT), TEXT]), True),
    ("code answered without tool", "code", msg([{"type": "text", "text": "Mean 99, SD 99"}]), False),
    ("mean 5.5 + stdev 9.99", "code", msg([code_result("mean 5.5\nstdev 9.99\n"), TEXT]), False),
    ("mean 5.5 + pstdev 9.99", "code", msg([code_result("mean 5.5\npstdev 9.99\n"), TEXT]), False),
    ("mean 5.5 + std_dev 9.99", "code", msg([code_result("mean 5.5\nstd_dev 9.99\n"), TEXT]), False),
    ("mean 5.5 + std 9.99", "code", msg([code_result("mean 5.5\nstd 9.99\n"), TEXT]), False),
    ("mean 5.5e3 + good SD", "code", msg([code_result("mean 5.5e3\nstd 2.8723\n"), TEXT]), False),
    ("mean 99 + SD 2.8723, no 5.5", "code", msg([code_result("mean 99\nstd 2.8723\n"), TEXT]), False),
    ("mean 15.5 + good SD", "code", msg([code_result("mean 15.5\nstd 2.8723\n"), TEXT]), False),
    ("mean 5.51 + good SD", "code", msg([code_result("mean 5.51\nstd 2.8723\n"), TEXT]), False),
    ("mean 1,005.5 + good SD (thousands comma)", "code", msg([code_result("mean 1,005.5\nstd 2.8723\n"), TEXT]), False),
    ("mean 25.5 + good SD", "code", msg([code_result("mean 25.5\nstd 2.8723\n"), TEXT]), False),
    ("mean 5.5x + good SD (letter after the number)", "code", msg([code_result("mean 5.5x\nstd 2.8723\n"), TEXT]), False),
    ("SD 1,002.8723 (thousands comma) + mean 5.5", "code", msg([code_result("mean 5.5\nsd 1,002.8723\n"), TEXT]), False),
    ("mean=5.5, followed by a comma", "code", msg([code_result("mean=5.5, sd=2.8723\n"), TEXT]), True),
    ("(5.5) in brackets", "code", msg([code_result("mean (5.5)\nstd (2.8723)\n"), TEXT]), True),
    ("sentence ending 'mean: 5.5.'", "code", msg([code_result("The mean: 5.5. The sd: 2.8723.\n"), TEXT]), True),
    ("mean,-5.5 (minus after a comma)", "code", msg([code_result("mean,-5.5\nsd 2.8723\n"), TEXT]), False),
    ("[0,-5.5, 2.8723] (list)", "code", msg([code_result("[0,-5.5, 2.8723]\n"), TEXT]), False),
    ("sd,-2.8723 (negative SD after a comma) + mean 5.5", "code", msg([code_result("mean 5.5\nsd,-2.8723\n"), TEXT]), False),
    ("x-5.5 (hyphen after a letter)", "code", msg([code_result("x-5.5\nsd 2.8723\n"), TEXT]), False),
    ("mean_-5.5 (hyphen after an underscore)", "code", msg([code_result("mean_-5.5\nsd 2.8723\n"), TEXT]), False),
    ("1e-5.5 (hyphen inside an exponent)", "code", msg([code_result("1e-5.5\nsd 2.8723\n"), TEXT]), False),
    ("mean -5.5 (ordinary minus after a space)", "code", msg([code_result("mean -5.5\nsd 2.8723\n"), TEXT]), False),
    ("known limit: correct output graded FAIL (a hyphen directly before the number: mean-5.5)", "code", msg([code_result("mean-5.5\nsd 2.8723\n"), TEXT]), False),
    ("known limit: correct output graded FAIL (a hyphen directly before the number: 4-5.5)", "code", msg([code_result("4-5.5\nsd 2.8723\n"), TEXT]), False),
    ("known limit: right block, then a later wrong block", "code",
     msg([code_result(GOOD_OUT), code_result("mean 99\nsd 9.99\n"), TEXT]), True),
    ("known limit: correct output graded FAIL (comma, no space: 5.5,2.8723)", "code",
     msg([code_result("5.5,2.8723\n"), TEXT]), False),
    ("known limit: correct output graded FAIL (list with commas, no space)", "code",
     msg([code_result("[5.5,2.8723]\n"), TEXT]), False),
    ("known limit: Unicode minus before the number passes (mean -5.5 with U+2212)", "code",
     msg([code_result("mean \u22125.5\nstd 2.8723\n"), TEXT]), True),
    ("known limit: written-out power passes (5.5*10**3)", "code",
     msg([code_result("mean 5.5*10**3\nstd 2.8723\n"), TEXT]), True),
    ("known limit: fraction passes (5.5/2)", "code", msg([code_result("mean 5.5/2\nstd 2.8723\n"), TEXT]), True),
    ("known limit: space as digit grouping passes (1 005.5)", "code",
     msg([code_result("mean 1 005.5\nstd 2.8723\n"), TEXT]), True),
    ("known limit: thin space as digit grouping passes (1<U+2009>005.5)", "code",
     msg([code_result("mean 1\u2009005.5\nstd 2.8723\n"), TEXT]), True),
    ("known limit: apostrophe as digit grouping passes (1'005.5)", "code",
     msg([code_result("mean 1'005.5\nstd 2.8723\n"), TEXT]), True),
    ("known limit: written-out power passes (5.5 x 10^3)", "code",
     msg([code_result("mean 5.5 x 10^3\nstd 2.8723\n"), TEXT]), True),
    ("known limit: percent sign after the number passes (5.5%)", "code",
     msg([code_result("mean 5.5%\nstd 2.8723\n"), TEXT]), True),
    ("known limit: answer only before the search, final text is '.'", "search",
     msg([TEXT, S_OK, {"type": "text", "text": "."}], searches=1), True),
    ("result block type is code_execution_tool_result", "code",
     msg([{"type": "code_execution_tool_result", "tool_use_id": "srvtoolu_1", "content": {
         "type": "code_execution_result", "stdout": GOOD_OUT, "stderr": "", "return_code": 0, "content": []}}, TEXT]),
     False),
    ("mean 5.5 only, no SD", "code", msg([code_result("mean 5.5\n"), TEXT]), False),
    ("SD printed as 2.87 (two places)", "code", msg([code_result("mean 5.5\nstd 2.87\n"), TEXT]), False),
    ("Mean 5.5 + 'Sample std (n-1): 3.0277'", "code",
     msg([code_result("Mean: 5.5\nSample std (n-1): 3.0277\n"), TEXT]), True),
    ("Mean 5.5 + 'std (ddof=1): 3.0277'", "code", msg([code_result("Mean: 5.5\nstd (ddof=1): 3.0277\n"), TEXT]), True),
    ("unlabelled 5.5 2.8723 3.0277", "code", msg([code_result("5.5 2.8723 3.0277\n"), TEXT]), True),
    ("labelled mean + population + sample SD", "code", msg([code_result(GOOD_OUT), TEXT]), True),
    ("5.5 in one block, SD in another", "code",
     msg([code_result("mean 5.5\n"), code_result("std 2.8723\n"), TEXT]), False),
    ("full good output only in a return_code 1 block", "code",
     msg([code_result(GOOD_OUT, rc=1), code_result("hello\n"), TEXT]), False),
    ("code ended max_tokens", "code", msg([code_result(GOOD_OUT), TEXT], stop="max_tokens"), False),
    ("code with no text answer", "code", msg([code_result(GOOD_OUT)]), False),
    ("code error result", "code", msg([C_ERR, TEXT]), False),
]

bad = 0
for name, mode, response, want in CASES:
    ok, reason = grade(mode, response)
    fine = ok == want
    bad += not fine
    print(f"{'ok  ' if fine else 'WRONG'} {name}: expected {'PASS' if want else 'FAIL'}, got "
          f"{'PASS' if ok else 'FAIL'} ({reason})")
print("negative control: OK" if not bad else f"negative control: FAILED ({bad} case(s))")
sys.exit(1 if bad else 0)
