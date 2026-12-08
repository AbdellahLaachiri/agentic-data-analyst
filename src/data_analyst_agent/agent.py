"""The agent loop: think -> call tools -> observe -> repeat, until an answer."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .llm import LLM
from .tools import TOOL_SCHEMAS, DataTools, ToolError

SYSTEM_PROMPT = """You are a careful data analyst working on a CSV file.

How to work:
1. Call inspect_dataset first to learn the columns and data quality.
2. Use run_python to compute every number you report. Never guess a figure.
3. If code fails, read the error, fix the code and try again.
4. When a chart helps, plot it and call save_chart('short_name').
5. Stop when the question is answered. Keep it to a handful of tool calls.

Final answer: a short Markdown report with a one-line conclusion first, then
the key figures (with units), then any caveats about data quality. Mention
chart file names if you saved any."""


@dataclass
class AgentResult:
    answer: str
    steps: int
    charts: list[str]
    input_tokens: int
    output_tokens: int
    stopped_because: str
    trace: list[dict] = field(default_factory=list)


class DataAnalystAgent:
    def __init__(
        self,
        llm: LLM,
        tools: DataTools,
        max_steps: int = 12,
        on_event: Callable[[str, dict], None] | None = None,
    ):
        self.llm = llm
        self.tools = tools
        self.max_steps = max_steps
        self.on_event = on_event or (lambda kind, data: None)

    def run(self, question: str) -> AgentResult:
        messages: list[dict] = [{"role": "user", "content": question}]
        trace: list[dict] = []
        tokens_in = tokens_out = 0

        for step in range(1, self.max_steps + 1):
            response = self.llm.complete(system=SYSTEM_PROMPT, messages=messages, tools=TOOL_SCHEMAS)
            tokens_in += response.input_tokens
            tokens_out += response.output_tokens
            if response.text:
                self.on_event("thought", {"step": step, "text": response.text})

            if response.stop_reason in ("refusal", "max_tokens"):
                return self._result(response.text, step, tokens_in, tokens_out, response.stop_reason, trace)

            if not response.tool_calls:
                return self._result(response.text, step, tokens_in, tokens_out, "answered", trace)

            messages.append({"role": "assistant", "content": response.raw_content})
            results = []
            for call in response.tool_calls:
                self.on_event("tool_call", {"step": step, "name": call.name, "input": call.input})
                started = time.perf_counter()
                try:
                    output, is_error = self.tools.call(call.name, call.input), False
                except ToolError as exc:
                    output, is_error = str(exc), True
                elapsed = round(time.perf_counter() - started, 2)
                self.on_event("tool_result", {"step": step, "name": call.name, "output": output, "error": is_error})
                trace.append(
                    {
                        "step": step,
                        "tool": call.name,
                        "input": call.input,
                        "output": output,
                        "error": is_error,
                        "seconds": elapsed,
                    }
                )
                results.append({"type": "tool_result", "tool_use_id": call.id, "content": output, "is_error": is_error})
            # All results of one turn go back in a single user message.
            messages.append({"role": "user", "content": results})

        return self._result(
            "Stopped: step limit reached before a final answer.",
            self.max_steps,
            tokens_in,
            tokens_out,
            "max_steps",
            trace,
        )

    def _result(self, answer, steps, tin, tout, why, trace) -> AgentResult:
        return AgentResult(answer, steps, list(self.tools.charts), tin, tout, why, trace)


def write_report(result: AgentResult, question: str, output_dir: Path) -> Path:
    """Write the answer, embedded charts and the full tool trace to disk."""
    output_dir = Path(output_dir)
    charts = "\n".join(f"![{c}]({c})" for c in result.charts)
    report = (
        f"# Analysis report\n\n**Question:** {question}\n\n{result.answer}\n\n{charts}\n\n"
        f"---\n_{result.steps} steps · {result.input_tokens} input / {result.output_tokens} output tokens · "
        f"stopped: {result.stopped_because}_\n"
    )
    path = output_dir / "report.md"
    path.write_text(report, encoding="utf-8")
    (output_dir / "trace.json").write_text(json.dumps(result.trace, indent=2, default=str), encoding="utf-8")
    return path
