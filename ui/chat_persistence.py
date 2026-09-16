"""Chat history persistence - survives a page refresh or app restart.

Streamlit's own `st.session_state` lives only for the current browser
connection: a hard refresh, a closed tab, or restarting the app process
all start a brand new, empty session - there is no built-in "remember
my conversation" behavior. This module gives AURA a simple, honest
version of that: the whole `chat_history` list built up in
`ui/streamlit_app.py::main()` (already a plain, JSON-serializable
structure - the graph's own state dict, per
tests/test_end_to_end_flow.py's own `json.dumps(result, default=str)`
guarantee) is written to a local file after every new investigation
turn, and read back in the next time a session starts with no history
of its own yet.

Deliberately simple and single-user: this is a local development tool
with no multi-tenant auth, so persistence is one shared file rather
than a per-browser/per-visitor store - two browser tabs open at once
will see (and can overwrite) the same saved history, which is the
correct tradeoff for "remember what I asked AURA," not a multi-tenant
product. Capped at the most recent `_MAX_PERSISTED_TURNS` so the file
can't grow without bound across a long-running local install.

Persistence is a convenience, never a hard requirement: any read/write
failure (missing file, corrupt JSON, read-only filesystem, disk full)
is swallowed and treated as "no saved history" - it must never crash
the app or block a real investigation from completing.
"""
import json
from pathlib import Path

_STORE_DIR = Path(__file__).resolve().parent.parent / ".aura_data"
_STORE_PATH = _STORE_DIR / "chat_history.json"
_MAX_PERSISTED_TURNS = 20


def load_chat_history() -> list[dict]:
    try:
        raw = _STORE_PATH.read_text(encoding="utf-8")
    except OSError:
        return []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if not isinstance(data, list):
        return []
    return data


def save_chat_history(chat_history: list[dict]) -> None:
    try:
        _STORE_DIR.mkdir(parents=True, exist_ok=True)
        trimmed = chat_history[-_MAX_PERSISTED_TURNS:]
        _STORE_PATH.write_text(json.dumps(trimmed, default=str), encoding="utf-8")
    except OSError:
        pass


def clear_chat_history() -> None:
    try:
        _STORE_PATH.unlink(missing_ok=True)
    except OSError:
        pass
