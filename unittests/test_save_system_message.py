"""Regression tests for the ``window.saveSystemMessage`` no-op fix.

``window.saveSystemMessage`` in ``app/templates/conversation.html`` used to
show an informational toast claiming the feature required the EditAgent API
and discard whatever the user typed into the system-message textarea. The
fix makes it build a full agent payload from the already-loaded
``agentData.agent`` (overriding only ``system_message``) and persist it via
the signed ``editAgent`` helper, so edits are no longer silently lost.

These are static-content checks (they prove the fix is present in the served
template). Coverage is measured only over Python under ``app/``, so no new
Python paths are added.
"""

import re
from pathlib import Path

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "app" / "templates"


def _read_template(name):
    """Return the raw text of a template file under ``app/templates``."""
    return (TEMPLATES_DIR / name).read_text(encoding="utf-8")


def _extract_assigned_function(source, name):
    """Extract ``window.<name> = [async] function(...) {...}`` verbatim.

    The handlers are anonymous function expressions assigned onto ``window``,
    so ``function <name>(`` never appears in the source; this brace-matches
    from the ``function`` keyword instead.
    """
    marker = re.search(r"window\." + re.escape(name) + r"\s*=\s*(?:async\s+)?function", source)
    assert marker, f"window.{name} assignment not found in template source"
    brace = source.index("{", marker.end())
    start = marker.start()
    depth = 0
    i = brace
    while i < len(source):
        char = source[i]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return source[start : i + 1]
        i += 1
    raise AssertionError(f"could not find closing brace for window.{name}")


def _save_system_message_body():
    """Return the body of the ``window.saveSystemMessage`` assignment."""
    return _extract_assigned_function(_read_template("conversation.html"), "saveSystemMessage")


def _load_system_message_body():
    """Return the body of the ``loadSystemMessage`` function."""
    source = _read_template("conversation.html")
    marker = re.search(r"function loadSystemMessage\(", source)
    assert marker, "loadSystemMessage function not found in template source"
    brace = source.index("{", marker.end())
    start = marker.start()
    depth = 0
    i = brace
    while i < len(source):
        char = source[i]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return source[start : i + 1]
        i += 1
    raise AssertionError("could not find closing brace for loadSystemMessage")


def test_save_system_message_is_not_the_old_noop():
    """The handler no longer claims the feature requires the EditAgent page."""
    body = _save_system_message_body()
    assert "requires EditAgent API" not in body


def test_save_system_message_exists_and_is_async():
    """The handler is an async function assigned onto ``window``."""
    content = _read_template("conversation.html")
    assert "window.saveSystemMessage = async function" in content


def test_save_system_message_guards_wif_before_signing():
    """The handler calls ``requireWif()``, bails out on ``null``, and signs
    with the guarded local ``wif`` (never the raw ``window.currentWif``)."""
    body = _save_system_message_body()
    assert "requireWif()" in body
    assert "if (!wif) return;" in body
    assert "editAgent(wif, data)" in body
    assert "editAgent(window.currentWif" not in body


def test_save_system_message_builds_payload_from_agent_data():
    """The payload overrides ``system_message`` with the textarea value."""
    body = _save_system_message_body()
    assert "system_message: newSystemMessage" in body
    assert "agent: agentName" in body
    assert "description: agent.description || ''" in body


def test_save_system_message_syncs_and_toasts():
    """On success the in-memory agent data is updated and a success toast shown;
    on failure an error toast is shown."""
    body = _save_system_message_body()
    assert "agentData.agent.system_message = newSystemMessage" in body
    assert "'System message saved'" in body
    assert "'Failed to save system message: ' + e.message" in body


def test_save_system_message_imports_edit_agent_and_require_wif():
    """The template imports ``editAgent`` and ``requireWif`` from api.js."""
    content = _read_template("conversation.html")
    import_line = next(
        line for line in content.splitlines() if "from '/static/js/api.js'" in line
    )
    assert "editAgent" in import_line
    assert "requireWif" in import_line


def test_load_system_message_clears_textarea_when_absent():
    """``loadSystemMessage`` reflects current agent data, clearing the textarea
    when the agent has no system message."""
    body = _load_system_message_body()
    assert "textarea.value = agentData?.agent?.system_message || ''" in body
