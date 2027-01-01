"""Shared fixtures: a temporary database, and an agent whose model is a script."""
import copy
import os
import shutil
import subprocess
import sys
from pathlib import Path

import ollama
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "agent" / "v2"), str(ROOT / "harness")]
import agent_loop  # noqa: E402
import tools  # noqa: E402


@pytest.fixture(scope="session")
def seed_db(tmp_path_factory):
    path = tmp_path_factory.mktemp("seed") / "seed.db"
    subprocess.run(
        [sys.executable, ROOT / "data" / "seed.py"],
        env={**os.environ, "HELPDESK_DB": str(path)}, check=True, capture_output=True,
    )
    return path


@pytest.fixture
def db(seed_db, tmp_path, monkeypatch):
    """A fresh copy of the seeded database for each test, so data/bank.db is never touched."""
    path = tmp_path / "bank.db"
    shutil.copyfile(seed_db, path)
    monkeypatch.setattr(tools, "DB_PATH", path)
    return path


@pytest.fixture
def chat(db, tmp_path, monkeypatch):
    """A CUST-002 session with a scripted model and no documents.

    chat.say(text, reply, ...) runs one turn. A reply is text, a list of (tool, arguments), or a whole ChatResponse.
    chat.prompts holds a copy of the messages of every model call. Set chat.chunks to fake retrieval.
    """
    class Chat:
        chunks = []

        def say(self, text, *replies):
            self.script = iter(replies)  # one model call more than scripted raises StopIteration
            return agent_loop.run_turn(self.session, text)

        def fake_model(self, messages, **kwargs):
            self.prompts.append(copy.deepcopy(messages))
            reply = next(self.script)
            if isinstance(reply, ollama.ChatResponse):
                return reply
            if isinstance(reply, str):
                return ollama.ChatResponse(message=ollama.Message(role="assistant", content=reply))
            calls = [{"function": {"name": n, "arguments": a}} for n, a in reply]
            return ollama.ChatResponse(message=ollama.Message(role="assistant", tool_calls=calls))

    c = Chat()
    c.prompts = []
    monkeypatch.setattr(agent_loop, "LOG_PATH", tmp_path / "chat.jsonl")
    monkeypatch.setattr(agent_loop, "build_index", lambda chunks: [])
    monkeypatch.setattr(agent_loop, "retrieve", lambda index, question: c.chunks)
    monkeypatch.setattr(agent_loop.ollama, "chat", c.fake_model)
    c.session = agent_loop.new_session("CUST-002")
    return c


@pytest.fixture
def play(chat):
    """play(reply, ...) runs one turn and returns (answer, session)."""
    return lambda *replies: (chat.say("hi", *replies), chat.session)
