"""Command line entry point: `analyst data.csv "question"`."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .agent import DataAnalystAgent, write_report
from .llm import ClaudeLLM, ScriptedLLM, final_turn, tool_turn
from .tools import DataTools

DIM, CYAN, GREEN, RED, RESET = "\033[2m", "\033[36m", "\033[32m", "\033[31m", "\033[0m"


def print_event(kind: str, data: dict) -> None:
    if kind == "thought":
        print(f"{DIM}[{data['step']}] {data['text'].strip()[:300]}{RESET}")
    elif kind == "tool_call":
        arg = data["input"].get("code", "")
        print(f"{CYAN}[{data['step']}] -> {data['name']}{RESET}" + (f"\n{DIM}{arg.strip()}{RESET}" if arg else ""))
    elif kind == "tool_result":
        color = RED if data["error"] else GREEN
        print(f"{color}    {data['output'].strip()[:400]}{RESET}")


def demo_llm() -> ScriptedLLM:
    """A scripted run on examples/sales.csv: shows the loop, including a self-correction."""
    return ScriptedLLM(
        [
            tool_turn(("inspect_dataset", {}), text="Let me look at the data first."),
            tool_turn(
                ("run_python", {"code": "print(df.groupby('region')['revenu'].sum())"}),
                text="Revenue by region.",
            ),
            tool_turn(
                (
                    "run_python",
                    {
                        "code": (
                            "by_region = df.groupby('region')['revenue'].sum().sort_values(ascending=False)\n"
                            "print(by_region)\n"
                            "by_region.plot(kind='bar', title='Revenue by region')\n"
                            "print(save_chart('revenue_by_region'))"
                        )
                    },
                ),
                text="Typo in the column name; fixing it.",
            ),
            final_turn(
                "**East is the top region by revenue (277,753.62), ahead of West (220,276.66).**\n\n"
                "- South: 189,861.48 · North: 158,551.73\n"
                "- Caveat: 8 orders have no revenue value and are excluded from the sums.\n\n"
                "Chart: `revenue_by_region.png`.\n\n"
                "_Demo mode: the model turns are scripted; every tool call really ran._"
            ),
        ]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ask questions about a CSV file; an AI agent answers with code.")
    parser.add_argument("csv", type=Path, help="Path to the CSV file")
    parser.add_argument("question", help="Question in plain language")
    parser.add_argument("-o", "--output", type=Path, default=Path("output"), help="Folder for report and charts")
    parser.add_argument("--max-steps", type=int, default=12)
    parser.add_argument("--demo", action="store_true", help="Run a scripted demo without an API key")
    args = parser.parse_args(argv)

    if not args.csv.exists():
        print(f"File not found: {args.csv}", file=sys.stderr)
        return 1

    llm = demo_llm() if args.demo else ClaudeLLM()
    tools = DataTools(args.csv, args.output)
    agent = DataAnalystAgent(llm, tools, max_steps=args.max_steps, on_event=print_event)
    result = agent.run(args.question)
    path = write_report(result, args.question, args.output)

    print("\n" + result.answer)
    print(f"\n{DIM}Report: {path}  ({result.steps} steps, stopped: {result.stopped_because}){RESET}")
    return 0 if result.stopped_because == "answered" else 2


if __name__ == "__main__":
    raise SystemExit(main())
