import pytest

from data_analyst_agent.tools import DataTools, ToolError, check_code


@pytest.fixture
def tools(tmp_path):
    csv = tmp_path / "data.csv"
    csv.write_text("city,sales\nParis,10\nLyon,5\nParis,7\n")
    return DataTools(csv, tmp_path / "out")


def test_inspect_dataset_reports_shape_and_columns(tools):
    out = tools.inspect_dataset()
    assert '"rows": 3' in out
    assert "city" in out and "sales" in out


def test_run_python_returns_stdout(tools):
    out = tools.run_python("print(df.groupby('city')['sales'].sum()['Paris'])")
    assert out.strip() == "17"


def test_run_python_reports_errors_for_self_correction(tools):
    with pytest.raises(ToolError, match="KeyError"):
        tools.run_python("print(df['missing_column'])")


def test_charts_are_saved(tools):
    out = tools.run_python("df.plot(kind='bar', x='city', y='sales'); print(save_chart('sales'))")
    assert "sales.png" in out
    assert (tools.output_dir / "sales.png").exists()
    assert tools.charts == ["sales.png"]


@pytest.mark.parametrize(
    "code",
    ["import os", "from subprocess import run", "open('x.txt', 'w')", "eval('1+1')", "df.__class__"],
)
def test_dangerous_code_is_blocked(code):
    with pytest.raises(ToolError):
        check_code(code)


def test_timeout(tmp_path):
    csv = tmp_path / "d.csv"
    csv.write_text("a\n1\n")
    tools = DataTools(csv, tmp_path, timeout_s=1)
    with pytest.raises(ToolError, match="timed out"):
        tools.run_python("while True: pass")
