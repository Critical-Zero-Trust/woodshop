"""Lesson 6 experiments: one model, one effort level, one version of the question.

Run:  scripts/run.sh think_experiment.py MODEL EFFORT VARIANT [MAX_TOKENS]
      EFFORT   low | medium | high | xhigh | max | default (default = parameter not sent)
      VARIANT  complete | missing | wrong     tire question with the get_tire_data tool
               dump | json | cite             one request, no tool, all data in the message

Units: torque in ft-lb at the engine, mass in kg, lengths in m, grip as a coefficient of
friction (no unit), tread life in miles, prices in US dollars per set of four, cost in US dollars.

Course code: the loop and the printing of replies and tool calls are adapted from the example script of the course lesson
"What is thinking?" (https://academy.claude.com/courses/claude-platform-101/what-is-thinking). The course's code in them is the course
provider's and is not covered by this repository's Apache License 2.0 or CC BY 4.0; see the NOTICE file at the root of the repository.
"""
import json
import sys
import time

import anthropic

MAX_TOKENS = 32000      # thinking and answer share this limit, per request
MAX_TURNS = 6           # API requests in the loop
RUN_COST_CAP = 0.30     # US dollars; no further request is sent once a run passes this

# US dollars per million tokens (input, output), pricing page read in December 2026.
PRICES = {"claude-haiku-5-5": (0.10, 0.50),     # prompts up to 100,000 tokens
          "claude-sonnet-5-5": (2.00, 10.00),
          "claude-opus-5-5": (4.00, 20.00)}

ASK = ("My muscle car makes 500 ft-lb at the engine. Pick two tire setups for it: one for a "
       "street road trip that may see rain, one for a dry drag strip day. ")
FIGURES = ("A launch needs a grip coefficient of about {rwd} with rear-wheel drive and about "
           "{awd} with all-wheel drive (assumes first gear 3.0, final drive 3.5, 85% driveline "
           "efficiency, 1800 kg, half the weight on the rear at rest, centre of gravity 0.55 m "
           "high, wheelbase 2.8 m, 275/40R19 tires; the rear-wheel figure includes weight moving "
           "to the rear during launch). ")
END = ("The car is rear-wheel drive; say what would change with all-wheel drive. "
       "Weigh grip, wet weather, tread life and price.")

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
    "input_schema": {"type": "object",
                     "properties": {"tire": {"type": "string", "enum": list(TIRES)}},
                     "required": ["tire"]},
}

# One planted contradiction for dump and json: "half the weight on the rear" but the four
# corner weights give 760 of 1800 kg (42%) on the rear.
CORNERS = {"front_left": 520, "front_right": 520, "rear_left": 380, "rear_right": 380}


def build_content(variant):
    complete = ASK + FIGURES.format(rwd="1.44", awd="1.01") + END
    if variant == "complete":
        return complete
    if variant == "missing":     # no grip figures, gear ratios or tire size
        return (ASK + "The car weighs 1800 kg with half the weight on the rear at rest. " + END)
    if variant == "wrong":       # grip figures ten times too high
        return ASK + FIGURES.format(rwd="14.4", awd="10.1") + END
    if variant == "dump":
        notes = " ".join(f"{k.replace('_', ' ')} grips {v['grip_dry']} dry and {v['grip_wet']} wet, "
                         f"lasts {v['miles']} miles and costs ${v['set_price_usd']}." for k, v in TIRES.items())
        return (complete + "\n\nShop notes. " + notes + " On the scales last week the front left "
                "read 520 kg, the front right 520 kg, the rear left 380 kg and the rear right 380 kg.")
    if variant == "json":
        return (ASK + END + "\n\n" + json.dumps({
            "car": {"engine_torque_ft_lb": 500, "mass_kg": 1800, "rear_weight_fraction_at_rest": 0.5,
                    "cg_height_m": 0.55, "wheelbase_m": 2.8, "first_gear": 3.0, "final_drive": 3.5,
                    "driveline_efficiency": 0.85, "tire_size": "275/40R19"},
            "required_grip_coefficient": {"rwd": 1.44, "awd": 1.01},
            "scale_readings_kg": CORNERS, "tires": TIRES}, indent=1))
    if variant == "cite":
        sheet = "\n".join(f"{k}: dry grip {v['grip_dry']}. Wet grip {v['grip_wet']}. Tread life "
                          f"{v['miles']} miles. Set price {v['set_price_usd']} US dollars."
                          for k, v in TIRES.items())
        return [{"type": "document", "title": "Tire data sheet (made up)", "citations": {"enabled": True},
                 "source": {"type": "text", "media_type": "text/plain", "data": sheet}},
                {"type": "text", "text": complete}]
    raise SystemExit(f"unknown variant: {variant}")


def main():
    model, effort, variant = sys.argv[1:4]
    max_tokens = int(sys.argv[4]) if len(sys.argv) > 4 else MAX_TOKENS
    price_in, price_out = PRICES[model]
    params = dict(model=model, max_tokens=max_tokens,
                  thinking={"type": "adaptive", "display": "summarized"})
    if effort != "default":
        params["output_config"] = {"effort": effort}
    if variant in ("complete", "missing", "wrong"):
        params["tools"] = [TIRE_TOOL]
    messages = [{"role": "user", "content": build_content(variant)}]
    print(f"Model: {model}  effort: {effort}  variant: {variant}  max_tokens: {max_tokens}")
    print(f"Request: {json.dumps(messages[0]['content'])}\n")

    client = anthropic.Anthropic()
    total_in = total_out = total_think = citations = 0
    cost, turn, stop, started = 0.0, 0, None, time.time()
    while turn < MAX_TURNS and cost < RUN_COST_CAP:
        turn += 1
        with client.messages.stream(messages=messages, **params) as stream:
            r = stream.get_final_message()
        print(f"--- turn {turn} (served by {r.model}) ---")
        for block in r.content:
            if block.type == "thinking":
                print(f"Thinking: {block.thinking}")
            elif block.type == "text":
                print(block.text)
                for c in getattr(block, "citations", None) or []:
                    citations += 1
                    print(f"  [citation: {c.cited_text.strip()!r}]")
        details = getattr(r.usage, "output_tokens_details", None)
        think = getattr(details, "thinking_tokens", None)
        total_in += r.usage.input_tokens
        total_out += r.usage.output_tokens
        total_think += think or 0
        cost = (total_in * price_in + total_out * price_out) / 1e6
        stop = r.stop_reason
        print(f"Stop reason: {stop}")
        print(f"Usage: {r.usage.input_tokens} in, {r.usage.output_tokens} out "
              f"(of which thinking: {think if think is not None else 'not reported'})")
        if stop != "tool_use":
            break
        results = []
        for block in r.content:
            if block.type == "tool_use":
                data = TIRES.get(block.input.get("tire"))
                content = json.dumps(data) if data else "unknown tire"
                print(f"Tool call: {block.name} {block.input} -> {content}")
                results.append({"type": "tool_result", "tool_use_id": block.id,
                                "content": content, "is_error": data is None})
        messages += [{"role": "assistant", "content": r.content}, {"role": "user", "content": results}]

    print(f"\nSUMMARY model={model} effort={effort} variant={variant} requests={turn} last_stop={stop} "
          f"in={total_in} out={total_out} thinking={total_think} citations={citations} "
          f"cost_usd={cost:.5f} seconds={time.time() - started:.0f}")


if __name__ == "__main__":
    main()
