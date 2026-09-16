"""Tests for ui/chat_persistence.py - the local "survive a page refresh"
chat history store. `tests/conftest.py::_isolate_chat_history_store`
already points `_STORE_PATH` at a throwaway tmp_path file for every
test in the suite, so these tests exercise the real read/write/clear
functions against that isolated path.
"""
import json

from ui import chat_persistence


def test_load_returns_empty_list_when_no_file_exists():
    assert chat_persistence.load_chat_history() == []


def test_save_then_load_roundtrips():
    history = [{"query": "American Red Cross", "state": {"identity_status": "verified"}}]
    chat_persistence.save_chat_history(history)

    loaded = chat_persistence.load_chat_history()

    assert loaded == history


def test_save_creates_the_store_file():
    assert not chat_persistence._STORE_PATH.exists()

    chat_persistence.save_chat_history([{"query": "x", "state": {}}])

    assert chat_persistence._STORE_PATH.exists()


def test_save_caps_at_the_max_persisted_turns():
    history = [{"query": f"charity {i}", "state": {}} for i in range(30)]

    chat_persistence.save_chat_history(history)
    loaded = chat_persistence.load_chat_history()

    assert len(loaded) == chat_persistence._MAX_PERSISTED_TURNS
    # The most RECENT turns are kept, not the oldest.
    assert loaded[-1]["query"] == "charity 29"
    assert loaded[0]["query"] == f"charity {30 - chat_persistence._MAX_PERSISTED_TURNS}"


def test_load_handles_corrupt_json_gracefully():
    chat_persistence._STORE_PATH.parent.mkdir(parents=True, exist_ok=True)
    chat_persistence._STORE_PATH.write_text("{not valid json", encoding="utf-8")

    assert chat_persistence.load_chat_history() == []


def test_load_handles_a_valid_json_value_that_is_not_a_list():
    chat_persistence._STORE_PATH.parent.mkdir(parents=True, exist_ok=True)
    chat_persistence._STORE_PATH.write_text(json.dumps({"not": "a list"}), encoding="utf-8")

    assert chat_persistence.load_chat_history() == []


def test_save_never_raises_when_the_directory_cannot_be_created(monkeypatch):
    def _boom(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(chat_persistence.Path, "mkdir", _boom)

    # Must not raise - persistence is a convenience, never a hard requirement.
    chat_persistence.save_chat_history([{"query": "x", "state": {}}])


def test_clear_chat_history_removes_the_file():
    chat_persistence.save_chat_history([{"query": "x", "state": {}}])
    assert chat_persistence._STORE_PATH.exists()

    chat_persistence.clear_chat_history()

    assert not chat_persistence._STORE_PATH.exists()


def test_clear_chat_history_is_a_no_op_when_no_file_exists():
    # Must not raise.
    chat_persistence.clear_chat_history()
