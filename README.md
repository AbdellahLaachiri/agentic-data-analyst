# Agentic Data Analyst

> Ask a question about a CSV file in plain language. An AI agent explores the data, writes and runs pandas code, fixes its own errors, draws charts and writes a short report.

![CI](https://github.com/AbdellahLaachiri/IA-AGENT-PROJECT-1/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

🇫🇷 *Un agent IA qui répond à des questions sur un fichier CSV : il inspecte les données, écrit et exécute du code pandas, corrige ses propres erreurs, génère des graphiques et rédige un rapport.*

## What it shows

| Skill | Where |
|---|---|
| Agent loop written by hand (no framework): reason → act → observe | [`agent.py`](src/data_analyst_agent/agent.py) |
| Tool use with strict JSON schemas | [`tools.py`](src/data_analyst_agent/tools.py) |
| Self-correction: errors go back to the model as `is_error` tool results | `agent.py`, `test_agent.py` |
| Guardrails: AST check on generated code, subprocess isolation, timeout, step limit, output truncation | `tools.py` |
| Observability: token usage, per-tool timing, full JSON trace | `report.md` / `trace.json` |
| Offline tests: a scripted LLM replays turns, so the loop is tested without an API key | [`tests/`](tests) |

## How it works

```mermaid
flowchart LR
    Q[Question] --> A{Claude}
    A -- inspect_dataset --> T1[Schema, stats, missing values]
    A -- run_python --> T2[Subprocess with df loaded<br/>AST check · 30 s timeout]
    T1 --> A
    T2 -- stdout / error / charts --> A
    A -- final answer --> R[report.md + charts + trace.json]
```

The model only sees two tools. Every figure in the answer must come from code it ran: the system prompt forbids guessing, and failing code is returned to the model with the traceback so it can fix it.

## Quick start

```bash
git clone https://github.com/AbdellahLaachiri/IA-AGENT-PROJECT-1
cd IA-AGENT-PROJECT-1
pip install -e ".[dev]"

# Try it without an API key: scripted model turns, real tool execution
analyst examples/sales.csv "Which region brings the most revenue?" --demo

# Real run with Claude
export ANTHROPIC_API_KEY=...   # or: ant auth login
analyst examples/sales.csv "Which product grew the most between Q1 and Q4? Show a chart."
```

Demo output (abridged):

```text
[1] -> inspect_dataset
    {"rows": 400, "missing_values": {"revenue": 8}, ...}
[2] -> run_python
    print(df.groupby('region')['revenu'].sum())
    Error: KeyError: 'Column not found: revenu'
[3] -> run_python                       <- the agent fixes its own typo
    East 277753.62 / West 220276.66 / South 189861.48 / North 158551.73
    [charts saved: revenue_by_region.png]

**East is the top region by revenue (277,753.62), ahead of West (220,276.66).**
- Caveat: 8 orders have no revenue value and are excluded from the sums.
```

![Revenue by region](examples/revenue_by_region.png)

## Project layout

```
src/data_analyst_agent/
  llm.py     Claude client + ScriptedLLM for tests (same interface)
  tools.py   inspect_dataset, run_python, code guardrails
  agent.py   the loop, step limit, trace, report writer
  cli.py     command line interface and demo script
tests/       14 tests, no network needed
```

## Configuration

| Variable / flag | Default | Meaning |
|---|---|---|
| `AGENT_MODEL` | `claude-opus-5-5` | Model used by the agent |
| `--max-steps` | 12 | Hard limit on model turns |
| `-o/--output` | `output/` | Where the report, charts and trace go |

## Safety note

The AST check and the separate process stop common mistakes (shell calls, file access, network), but they are not a security sandbox. Run it on your own data, or inside a container.

## Tests

```bash
pytest -q
ruff check .
```

## License

MIT
