from uuid import uuid4

from app.services.code_runner.capabilities import is_runnable_editor_language, runner_kind_for_language
from app.services.code_runner.python_exec import run_python_code
from app.services.code_runner.sql_exec import _split_statements, schema_for_interview


def test_runnable_languages():
    assert is_runnable_editor_language("python")
    assert is_runnable_editor_language("SQL")
    assert not is_runnable_editor_language("java")
    assert runner_kind_for_language("python") == "python"
    assert runner_kind_for_language("sql") == "sql"
    assert runner_kind_for_language("go") is None


def test_python_exec_ok():
    result = run_python_code("print(2 + 2)", timeout_sec=5)
    assert result["ok"] is True
    assert "4" in result["stdout"]


def test_python_exec_error():
    result = run_python_code("raise ValueError('boom')", timeout_sec=5)
    assert result["ok"] is False
    assert "boom" in result["stderr"] or "ValueError" in result["stderr"]


def test_split_sql_statements():
    stmts = _split_statements("CREATE TABLE t(id int); INSERT INTO t VALUES (1); SELECT * FROM t")
    assert len(stmts) == 3
    assert stmts[0].startswith("CREATE")
    assert "SELECT" in stmts[2]


def test_schema_stable_per_interview():
    iid = uuid4()
    assert schema_for_interview(iid) == schema_for_interview(iid)
    assert schema_for_interview(iid).startswith("iv_")
