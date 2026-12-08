from data_analyst_agent.agent import DataAnalystAgent, write_report
from data_analyst_agent.llm import ScriptedLLM, final_turn, tool_turn
from data_analyst_agent.tools import DataTools


def make_tools(tmp_path):
    csv = tmp_path / "data.csv"
    csv.write_text("city,sales\nParis,10\nLyon,5\n")
    return DataTools(csv, tmp_path / "out")


def test_loop_runs_tools_and_returns_answer(tmp_path):
    llm = ScriptedLLM(
        [
            tool_turn(("inspect_dataset", {})),
            tool_turn(("run_python", {"code": "print(df['sales'].sum())"})),
            final_turn("Total sales: 15"),
        ]
    )
    result = DataAnalystAgent(llm, make_tools(tmp_path)).run("Total sales?")

    assert result.answer == "Total sales: 15"
    assert result.stopped_because == "answered"
    assert result.steps == 3
    assert [t["tool"] for t in result.trace] == ["inspect_dataset", "run_python"]
    # The tool output was fed back to the model on the next turn.
    last_user_msg = llm.requests[2]["messages"][-1]
    assert last_user_msg["content"][0]["content"].strip() == "15"


def test_errors_are_sent_back_as_tool_errors(tmp_path):
    llm = ScriptedLLM(
        [
            tool_turn(("run_python", {"code": "print(df['nope'])"})),
            final_turn("done"),
        ]
    )
    result = DataAnalystAgent(llm, make_tools(tmp_path)).run("q")
    feedback = llm.requests[1]["messages"][-1]["content"][0]
    assert feedback["is_error"] is True
    assert "KeyError" in feedback["content"]
    assert result.trace[0]["error"] is True


def test_step_limit_stops_runaway_loops(tmp_path):
    llm = ScriptedLLM([tool_turn(("inspect_dataset", {})) for _ in range(5)])
    result = DataAnalystAgent(llm, make_tools(tmp_path), max_steps=3).run("q")
    assert result.stopped_because == "max_steps"
    assert result.steps == 3


def test_report_is_written(tmp_path):
    tools = make_tools(tmp_path)
    llm = ScriptedLLM([final_turn("Answer")])
    result = DataAnalystAgent(llm, tools).run("q")
    path = write_report(result, "q", tools.output_dir)
    assert "Answer" in path.read_text()
    assert (tools.output_dir / "trace.json").exists()
