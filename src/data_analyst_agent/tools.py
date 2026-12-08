"""Tools the analyst agent can call.

`run_python` executes model-written pandas code in a separate Python process
with a timeout. A small AST check blocks obviously dangerous calls (shell,
network, file deletion). This is a guardrail, not a security sandbox: run the
agent only on data and machines you trust, or inside a container.
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
import textwrap
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

BLOCKED_MODULES = {"os", "subprocess", "socket", "shutil", "requests", "urllib", "http", "sys"}
BLOCKED_CALLS = {"exec", "eval", "compile", "__import__", "open", "input"}
MAX_OUTPUT_CHARS = 6000

TOOL_SCHEMAS = [
    {
        "name": "inspect_dataset",
        "description": (
            "Return the dataset's shape, column types, missing values, the first rows "
            "and summary statistics. Call this first to understand the data."
        ),
        "strict": True,
        "input_schema": {"type": "object", "properties": {}, "required": [], "additionalProperties": False},
    },
    {
        "name": "run_python",
        "description": (
            "Run Python code. A pandas DataFrame named `df` is already loaded, and "
            "`pd`, `np` and `plt` (matplotlib) are imported. Print what you want to see. "
            "To save a chart, call `save_chart('name')` after plotting; it returns the file name. "
            "Imports of os, subprocess, socket, shutil, sys and file access are blocked. "
            "Timeout: 30 seconds."
        ),
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {"code": {"type": "string", "description": "Python code to execute."}},
            "required": ["code"],
            "additionalProperties": False,
        },
    },
]


class ToolError(Exception):
    """Raised for errors that should be reported back to the model."""


def check_code(code: str) -> None:
    """Reject code that imports blocked modules or calls blocked builtins."""
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        raise ToolError(f"SyntaxError: {exc}") from exc
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [a.name.split(".")[0] for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [(node.module or "").split(".")[0]]
        else:
            names = []
        for name in names:
            if name in BLOCKED_MODULES:
                raise ToolError(f"Import of '{name}' is not allowed.")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in BLOCKED_CALLS:
            raise ToolError(f"Call to '{node.func.id}()' is not allowed.")
        if isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            raise ToolError("Dunder attribute access is not allowed.")


_RUNNER = textwrap.dedent(
    """
    import json, warnings
    import numpy as np
    import pandas as pd
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    warnings.filterwarnings("ignore")

    _CHARTS = []
    def save_chart(name):
        safe = "".join(c for c in str(name) if c.isalnum() or c in "-_") or "chart"
        path = f"{safe}.png"
        plt.tight_layout()
        plt.savefig(path, dpi=110)
        plt.close("all")
        _CHARTS.append(path)
        return path

    df = pd.read_csv({csv!r})
    {code}
    print("\\n__CHARTS__" + json.dumps(_CHARTS))
    """
)


@dataclass
class DataTools:
    csv_path: Path
    output_dir: Path
    timeout_s: int = 30
    charts: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.csv_path = Path(self.csv_path).resolve()
        self.output_dir = Path(self.output_dir).resolve()
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self._df = pd.read_csv(self.csv_path)

    def call(self, name: str, args: dict) -> str:
        if name == "inspect_dataset":
            return self.inspect_dataset()
        if name == "run_python":
            return self.run_python(args.get("code", ""))
        raise ToolError(f"Unknown tool: {name}")

    def inspect_dataset(self) -> str:
        df = self._df
        info = {
            "file": self.csv_path.name,
            "rows": len(df),
            "columns": {c: str(t) for c, t in df.dtypes.items()},
            "missing_values": {c: int(n) for c, n in df.isna().sum().items() if n},
        }
        return (
            json.dumps(info, indent=2)
            + "\n\nFirst rows:\n"
            + df.head(5).to_string()
            + "\n\nSummary statistics:\n"
            + df.describe(include="all").round(2).to_string()
        )[:MAX_OUTPUT_CHARS]

    def run_python(self, code: str) -> str:
        check_code(code)
        script = _RUNNER.replace("{csv!r}", repr(str(self.csv_path))).replace("{code}", code)
        try:
            proc = subprocess.run(
                [sys.executable, "-I", "-c", script],
                check=False,
                cwd=self.output_dir,
                capture_output=True,
                text=True,
                timeout=self.timeout_s,
            )
        except subprocess.TimeoutExpired as exc:
            raise ToolError(f"Code timed out after {self.timeout_s}s.") from exc
        if proc.returncode != 0:
            # The last lines of the traceback are what the model needs to fix its code.
            raise ToolError("Error:\n" + "\n".join(proc.stderr.strip().splitlines()[-8:]))
        out, _, charts_json = proc.stdout.rpartition("__CHARTS__")
        new_charts = json.loads(charts_json or "[]")
        self.charts += [c for c in new_charts if c not in self.charts]
        result = out.strip() or "(no output)"
        if new_charts:
            result += f"\n[charts saved: {', '.join(new_charts)}]"
        if len(result) > MAX_OUTPUT_CHARS:
            result = result[:MAX_OUTPUT_CHARS] + "\n...[output truncated]"
        return result
