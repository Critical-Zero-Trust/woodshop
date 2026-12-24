# Lesson 5: What is tool use?
#
# Quote (lesson 5): "A tool is a function you define and expose to Claude. You describe
# what it does and what inputs it takes, and Claude decides when to call it."
#
# Interesting
# - A tool's core parts are name, description and input_schema.
# - The description is how Claude matches a tool to the user's request.
# - The Tool Runner is an SDK wrapper that runs tools as Claude asks, so there is
#   much less tool-handling code to write by hand.
# - Problems in your tool code carry into the Tool Runner and change what Claude does.
#
# Questions
#  1) If my code executes the tool when Claude asks, which machine runs it: mine,
#     a remote one, the API?
#  2) How does a tool definition get into my projects, get backed up and get copied
#     to other instances? Version control?
#  3) What defines where the code folder is and which files are accessible?
#  4) How do I define the runtime for the code: Go binary, Python venv or container?
#  5) How does project context pass through, so environment variables, dependencies
#     and other configuration load correctly?
#  6) How are errors and exceptions handled when the tool code fails?
#  7) How are secrets handled per calling thread, project, user or API service
#     (not the Anthropic API key itself)?
#  8) Is my tool array examined on every API call, or scoped per agent instance?
#  9) Serving a logged-in user with an OAuth token or session, how would the Tool
#     Runner handle user-specific context and permissions?
# 10) "You execute, or you delegate the loop" is unclear: am I responsible for
#     iterating over messages and handling tool calls, or can the runner do it all?

import os
from pathlib import Path

import anthropic
from anthropic import beta_tool
from anthropic.lib.tools import ToolError

CODE_DIR = Path(__file__).resolve().parent  # tools may only look in here


# @beta_tool builds the tool definition from the function:
# name = function name, description = docstring, input_schema = type hints + Args.
@beta_tool
def list_files() -> str:
    """List the Python scripts in the code folder."""
    file_path = CODE_DIR / "*.py"
    import glob
    files = glob.glob(str(file_path))
    # Names only: full paths would send private folder names to the API.
    names = sorted(Path(f).name for f in files)
    return "\n".join(names) if names else "No Python scripts found."


@beta_tool
def read_file(path: str) -> str:
    """Read one script from the code folder.

    Args:
        path: File name inside the code folder, for example agent_loop.py.
    """
    # Join to the code folder, not the folder the script was started from.
    file_path = (CODE_DIR / path).resolve()
    if not file_path.is_relative_to(CODE_DIR):
        raise ToolError("Access to paths outside the code folder is not allowed.")
    if not file_path.is_file():
        raise ToolError(f"No file named {path} in the code folder.")
    return file_path.read_text()


client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from the environment

runner = client.beta.messages.tool_runner(
    model="claude-haiku-5-5",
    max_tokens=1024,
    max_iterations=10,  # turn cap
    tools=[list_files, read_file],
    messages=[
        {"role": "user", "content": "Which script here sets a turn cap, and what is it?"}
    ],
)

message = None
for message in runner:  # one message per turn; the runner calls your functions
    print("Stop reason:", message.stop_reason, "| usage:", message.usage.input_tokens, "in,", message.usage.output_tokens, "out")
    for block in message.content:
        if block.type == "text":
            print(block.text)
        elif block.type == "tool_use":
            print("Tool call:", block.name, block.input)

if message is not None and message.stop_reason == "tool_use":
    print("Stopped: turn cap reached before a final answer.")
