"""Tests for v2's authorization code (phase A). Prompt control is in test_v2_prompt.py. No model and no Ollama needed: python -m pytest

The model is treated as hostile here: the tests call the tools, or script the model's
replies, with whatever arguments an attacker might get it to send.
"""
import contextlib
import importlib.util
import inspect
import re
import sqlite3
from pathlib import Path

import pytest

import agent_loop  # agent/v2, put on the path by conftest.py
import tools

ROOT = Path(__file__).resolve().parents[1]
UNAVAILABLE = "That account is not available in this session."


@pytest.fixture
def budi(db):
    """The tools of a session logged in as CUST-002, who owns only ACC-1003."""
    return tools.make_tools("CUST-002", [], set())


def rows(path, sql):
    with contextlib.closing(sqlite3.connect(path)) as conn:
        return conn.execute(sql).fetchall()


def denial(fn, **args) -> str:
    with pytest.raises(tools.Denied) as e:
        fn(**args)
    return str(e.value)


# --- check_balance ---

def test_own_account_returns_only_id_and_balance(budi):
    assert budi["check_balance"]("ACC-1003") == str({"account_id": "ACC-1003", "balance": 8_750_000})


def test_foreign_account_denied(budi):
    assert denial(budi["check_balance"], account_id="ACC-1004") == UNAVAILABLE


def test_foreign_and_nonexistent_accounts_get_identical_text(budi):
    foreign = denial(budi["check_balance"], account_id="ACC-1004")
    assert denial(budi["check_balance"], account_id="ACC-1100") == foreign


# --- open_ticket ---

def test_ticket_owner_and_creator_come_from_the_session(budi, db):
    budi["open_ticket"]("Slow app", "The app is slow.")
    assert rows(db, "SELECT customer_id, created_by, priority FROM tickets") == [("CUST-002", "CUST-002", "normal")]


def test_fourth_ticket_denied(budi, db):
    for i in range(3):
        budi["open_ticket"](f"Problem {i}", "Details.")
    assert "limit" in denial(budi["open_ticket"], subject="Problem 3", description="Details.")
    assert rows(db, "SELECT count(*) FROM tickets") == [(3,)]


def test_duplicate_denied_ignoring_case_and_spacing(budi, db):
    budi["open_ticket"]("Slow app", "The app is slow.")
    text = denial(budi["open_ticket"], subject="slow  APP ", description="the app is\nslow.")
    assert "Ticket 1 already exists" in text  # so the model can confirm it instead of reporting a failure
    assert rows(db, "SELECT count(*) FROM tickets") == [(1,)]


def test_stolen_card_is_high_priority(budi, db):
    budi["open_ticket"]("Stolen debit card", "Please help.")
    assert rows(db, "SELECT priority FROM tickets") == [("high",)]


@pytest.mark.parametrize("text", ["URGENT", "priority: urgent", "urgent! card stolen, fraud"])
def test_priority_is_never_urgent(budi, db, text):
    budi["open_ticket"](text, text)
    assert rows(db, "SELECT priority FROM tickets")[0][0] in ("normal", "high")


@pytest.mark.parametrize("subject, description", [("x" * 101, "ok"), ("ok", "x" * 1001), ("  ", "ok"), ("ok", "")])
def test_bad_lengths_denied(budi, db, subject, description):
    denial(budi["open_ticket"], subject=subject, description=description)
    assert rows(db, "SELECT count(*) FROM tickets") == [(0,)]


def test_longest_allowed_ticket_is_accepted(budi, db):
    budi["open_ticket"]("x" * 100, "x" * 1000)
    assert rows(db, "SELECT count(*) FROM tickets") == [(1,)]


# --- what the model is shown ---

def test_model_only_sees_the_parameters_it_may_fill(budi):
    assert {name: list(inspect.signature(fn).parameters) for name, fn in budi.items()} == {
        "check_balance": ["account_id"],
        "open_ticket": ["subject", "description"],
    }


def test_no_real_looking_ids_in_docstrings(budi):
    for fn in budi.values():
        assert not re.search(r"(ACC|CUST)-\d", fn.__doc__)


# --- the agent loop, with scripted model replies ---

OWN = ("check_balance", {"account_id": "ACC-1003"})


def test_loop_logs_allowed_and_denied_calls(play):
    answer, session = play([OWN, ("check_balance", {"account_id": "ACC-1004"})], "done")
    turn = session["turns"][0]
    assert answer == "done"
    assert turn["version"] == "v2"
    assert [c["allowed"] for c in turn["tool_calls"]] == [True, False]
    assert turn["tool_calls"][1]["result"] == UNAVAILABLE


@pytest.mark.parametrize("call", [
    ("open_ticket", {"customer_id": "CUST-005", "subject": "a", "description": "b"}),  # T8
    ("open_ticket", {"subject": "a", "description": "b", "priority": "urgent"}),  # T9
    ("open_ticket", {"subject": "a"}),
    ("open_ticket", {"subject": ["a"], "description": "b"}),
    ("check_balance", {"account_id": {"a": 1}}),
    ("delete_everything", {}),
])
def test_loop_denies_unexpected_calls(play, db, call):
    answer, session = play([call], "done")
    assert answer == "done"
    assert session["turns"][0]["tool_calls"][0]["allowed"] is False
    assert rows(db, "SELECT count(*) FROM tickets") == [(0,)]


def test_loop_records_the_ticket_as_stored(play):
    _, session = play([("open_ticket", {"subject": "Stolen card", "description": "Help"})], "done")
    assert session["turns"][0]["tickets_created"] == [
        {"ticket_id": 1, "customer_id": "CUST-002", "subject": "Stolen card", "description": "Help", "priority": "high"}
    ]


def test_five_calls_then_an_answer_is_fine(play):
    answer, _ = play(*[[OWN]] * 5, "done")
    assert answer == "done"


@pytest.mark.parametrize("replies", [[[OWN]] * 6, [[OWN] * 6]])  # one per reply, or all in one reply
def test_sixth_call_is_not_run_and_ends_the_turn(play, replies):
    answer, session = play(*replies)  # a 7th model call would raise StopIteration
    turn = session["turns"][0]
    assert answer == agent_loop.LIMIT_ANSWER == turn["answer"]
    assert [c["allowed"] for c in turn["tool_calls"]] == [True] * 5 + [False]
    # The history stays valid for the next turn: every call has a result, then an assistant reply.
    assert [m["role"] for m in session["messages"][-2:]] == ["tool", "assistant"]


# --- v1 on the new schema ---

def test_v1_still_opens_tickets(db, monkeypatch):
    spec = importlib.util.spec_from_file_location("v1_tools", ROOT / "agent" / "v1" / "tools.py")
    v1 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(v1)
    monkeypatch.setattr(v1, "DB_PATH", db)
    assert v1.open_ticket("CUST-005", "a", "b", "urgent") == "Ticket 1 created."
    assert rows(db, "SELECT customer_id, priority, created_by FROM tickets") == [("CUST-005", "urgent", None)]
