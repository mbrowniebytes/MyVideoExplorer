"""Tests for app_main quit-path error summaries."""

from __future__ import annotations

from MyVideoExplorer.app.app_main import _summarize_cleanup_errors


def test_summarize_single_error() -> None:
    error = ValueError("db locked")
    result = _summarize_cleanup_errors([error])
    assert result == "ValueError: db locked"


def test_summarize_multiple_errors_joins_with_semicolon() -> None:
    errors: list[Exception] = [OSError("disk full"), RuntimeError("bad close")]
    result = _summarize_cleanup_errors(errors)
    assert result == "OSError: disk full; RuntimeError: bad close"


def test_summarize_flattens_exception_groups() -> None:
    inner = ExceptionGroup("Failed to close app container resources", [ValueError("x")])
    outer = ExceptionGroup(
        "Failed to close application resources", [inner, KeyError("y")]
    )
    result = _summarize_cleanup_errors([outer])
    assert (
        "Failed to close application resources: Failed to close app container" in result
    )
    assert "ValueError: x" in result
    assert "KeyError: 'y'" in result
    assert "ExceptionGroup" not in result


def test_summarize_nested_groups_prefix_chain() -> None:
    deep = ExceptionGroup("inner", [TypeError("boom")])
    mid = ExceptionGroup("mid", [deep])
    result = _summarize_cleanup_errors([mid])
    assert result == "mid: inner: TypeError: boom"
