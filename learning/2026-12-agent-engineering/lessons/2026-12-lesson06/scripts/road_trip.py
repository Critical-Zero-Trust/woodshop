# Course code: this script adapts the example script of the course lesson "What is thinking?"
# (https://academy.claude.com/courses/claude-platform-101/what-is-thinking). The loop, the thinking and effort settings, the printing of
# thinking, text, stop reason and tool calls, and two comments are the course's; the tire tool, the question, the data, the model id,
# the turn cap and the model, turn and usage lines are the learner's. The course's
# code is the course provider's and is not covered by this repository's Apache License 2.0 or CC BY 4.0; see the NOTICE file at the
# root of the repository. Run it with scripts/run.sh road_trip.py [effort]. It makes paid requests.
"""
Founding interesting
    Thinking is not a good way to solve math problems - accuracy or consistency
    By default, thinking does not cite its authoritative statements
    Units are not declared throughout the response: 'wet grip of 0.45' does not specify that it is a coefficient of friction.
    The training ciriculum state the Opus is thinking, but then able to run this example with Haiku 5.5

I wonder / Questions 
    If a critical piece of information is left out, would it stop the reasoning process?
    what is information provided was way off, would it know enough to stop the process?
    Does the reasoning process function as pre-approved followon API call sequence?
    The "turns cap" control seem to only limit the number of iterations between the AGENT and API call, not the number of reasoning steps.
    Is Token usage the only way to control a run away reasoning process?
    The cirriculum states THINKING is useful for finding indescrepancies or gaps in information - both as a dump of all the info, post single AGENT call, or highly structured data inputs.
    How would Haiku on Max VS Sonnet Normal VS Opus Low differ in their reasoning and handling of missing or incorrect information?
"""



"""Muscle car version of the lesson's road trip script ("What is thinking?").

Lesson                              Here
road trip with two stops            two tire setups: street trip and track day
weighing weather and drive time     weighing grip, wet road, tread life and price
get_weather(city), made up          get_tire_data(tire), made up

Run:  scripts/run.sh road_trip.py          effort high, as in the lesson
      scripts/run.sh road_trip.py low      same question, less thinking
"""
import json
import sys

import anthropic

# --- configuration ----------------------------------------------------------
MODEL = "claude-haiku-5-5"      # lesson uses claude-opus-5; this one costs far less
MAX_TOKENS = 16000              # thinking and answer share this limit
EFFORT = sys.argv[1] if len(sys.argv) > 1 else "high"   # low | medium | high | xhigh | max
THINKING = {"type": "adaptive", "display": "summarized"}  # without display, no thinking text
MAX_TURNS = 10

QUESTION = (
    "My muscle car makes 500 ft-lb at the engine. Pick two tire setups for it: one for a "
    "street road trip that may see rain, one for a dry drag strip day. A launch needs a grip "
    "coefficient of about 1.44 with rear-wheel drive and about 1.01 with all-wheel drive "
    "(assumes first gear 3.0, final drive 3.5, 85% driveline efficiency, 1800 kg, half the "
    "weight on the rear at rest, centre of gravity 0.55 m high, wheelbase 2.8 m, 275/40R19 "
    "tires; the rear-wheel figure includes weight moving to the rear during launch). "
    "The car is rear-wheel drive; say what would change with all-wheel drive. "
    "Weigh grip, wet weather, tread life and price."
)

# Made-up numbers for the exercise, not data about real tires.
TIRES = {
    "all_season": {"grip_dry": 0.85, "grip_wet": 0.65, "miles": 50000, "set_price_usd": 700},
    "summer_performance": {"grip_dry": 1.05, "grip_wet": 0.85, "miles": 25000, "set_price_usd": 1100},
    "semi_slick": {"grip_dry": 1.25, "grip_wet": 0.70, "miles": 10000, "set_price_usd": 1500},
    "drag_radial": {"grip_dry": 1.55, "grip_wet": 0.45, "miles": 5000, "set_price_usd": 1300},
}

TIRE_TOOL = {
    "name": "get_tire_data",
    "description": "Get grip (dry and wet), tread life and price for one kind of tire.",
    "input_schema": {
        "type": "object",
        "properties": {"tire": {"type": "string", "enum": list(TIRES)}},
        "required": ["tire"],
    },
}
# ----------------------------------------------------------------------------

client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from the environment
messages = [{"role": "user", "content": QUESTION}]
print(f"Model: {MODEL}  effort: {EFFORT}")

for turn in range(1, MAX_TURNS + 1):
    response = client.messages.create(
        model=MODEL,
        max_tokens=MAX_TOKENS,
        thinking=THINKING,
        output_config={"effort": EFFORT},   # inside output_config, not beside thinking
        tools=[TIRE_TOOL],
        messages=messages,
    )

    print(f"\n--- turn {turn} ---")
    for block in response.content:
        if block.type == "thinking":
            print(f"Thinking: {block.thinking}")
        elif block.type == "text":
            print(block.text)

    print(f"Stop reason: {response.stop_reason}")
    print(f"Usage: {response.usage.input_tokens} in, {response.usage.output_tokens} out")
    if response.stop_reason != "tool_use":
        break

    tool_results = []
    for block in response.content:
        if block.type == "tool_use":
            data = TIRES.get(block.input.get("tire"))
            result = json.dumps(data) if data else "unknown tire"
            print(f"Tool call: {block.name} {block.input} -> {result}")
            tool_results.append({
                "type": "tool_result",
                "tool_use_id": block.id,
                "content": result,
                "is_error": data is None,
            })

    # Send Claude's response back unchanged, thinking blocks included.
    messages.append({"role": "assistant", "content": response.content})
    messages.append({"role": "user", "content": tool_results})
else:
    print(f"\nStopped after {MAX_TURNS} turns without a final answer.")
