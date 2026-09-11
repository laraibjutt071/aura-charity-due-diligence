"""Tests for the Phase 1 LangGraph foundation.

These tests verify the graph compiles and executes correctly. They do NOT
test any real charity investigation logic, since none exists yet.
"""
from app.agents.graph import build_graph, get_graph


def test_graph_compiles():
    graph = build_graph()
    assert graph is not None


def test_graph_executes_with_query():
    graph = build_graph()
    result = graph.invoke({"user_query": "Is the Red Cross a good charity?"})

    assert result["status"] == "intake_complete"
    assert result["user_query"] == "Is the Red Cross a good charity?"


def test_graph_handles_empty_query():
    graph = build_graph()
    result = graph.invoke({"user_query": ""})

    assert result["status"] == "intake_empty_query"


def test_get_graph_is_cached():
    first = get_graph()
    second = get_graph()
    assert first is second


def test_graph_state_does_not_contain_fake_charity_data():
    graph = build_graph()
    result = graph.invoke({"user_query": "Tell me about a charity"})

    # Phase 1 must never populate real-looking charity data.
    assert result.get("organization") is None
    assert result.get("financial_metrics") is None
    assert result.get("final_verdict") is None
