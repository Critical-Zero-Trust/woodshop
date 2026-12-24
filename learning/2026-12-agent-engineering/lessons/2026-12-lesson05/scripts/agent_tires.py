#!/usr/bin/env python3.13
"""Tool runner example: Claude asks, this program runs the calculator in its own venv."""
import anthropic
from anthropic import beta_tool
from anthropic.lib.tools import ToolError

from tire_run import DESCRIPTION, run_calc

QUESTION = "tire setup required for 500 ft lb torque, state assumptions; answer two wheel and AWD"
SYSTEM = ("Take every number from the tool's output; do not calculate yourself. State the assumptions "
          "the tool used and its limits. Keep the answer short.")


@beta_tool(name="tire_requirement", description=DESCRIPTION)
def tire_requirement(torque_ftlb: float, torque_at: str = "engine", gear_ratio: float | None = None,
                     final_drive: float | None = None, driveline_efficiency: float | None = None,
                     mass_kg: float | None = None, rear_weight_fraction: float | None = None,
                     cg_height_m: float | None = None, wheelbase_m: float | None = None) -> str:
    try:
        return run_calc(dict(locals()))
    except RuntimeError as exc:
        raise ToolError(str(exc)) from None


client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from the environment
runner = client.beta.messages.tool_runner(
    model="claude-haiku-5-5",
    max_tokens=2048,
    max_iterations=6,  # turn cap
    system=SYSTEM,
    tools=[tire_requirement],
    messages=[{"role": "user", "content": QUESTION}],
)

print("Question:", QUESTION)
message = None
total_in = total_out = 0
for message in runner:
    total_in += message.usage.input_tokens
    total_out += message.usage.output_tokens
    print("Stop reason:", message.stop_reason, "| usage:", message.usage.input_tokens, "in,",
          message.usage.output_tokens, "out")
    for block in message.content:
        if block.type == "text":
            print(block.text)
        elif block.type == "tool_use":
            print("Tool call:", block.name, block.input)
print("Total tokens:", total_in, "in,", total_out, "out")
if message is None or message.stop_reason != "end_turn":
    raise SystemExit("Stopped without a final answer.")
