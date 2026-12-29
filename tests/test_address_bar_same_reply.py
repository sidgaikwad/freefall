"""A search typed into the browser's address bar runs without a question, also
when the shortcut that focuses the bar and the text come in one reply.

"Open Chrome and search for gaming channels" is written as `press cmd+l`, then
`type "gaming channels\\n"`, milliseconds apart. The typed line used to be
checked before Cmd+L had run, with focus unknown, so it always asked. Now a
client that sends a settled focus report (capability `focus.settled`) makes
such a line wait for it. Only when the check runs changes, never what it
decides: a chat box, a form field or no report at all still ask.
"""

from __future__ import annotations

import asyncio
import json

import pytest
from brain_host import as_brain_host
from test_elements import client, payload
from test_server import frame, send

import freefall.server.dispatch as dispatch
from freefall.providers.fake import FakeProvider

ADDRESS = {"role": "AXTextField", "title": "Address and search bar"}
MESSAGE = {"role": "AXTextArea", "title": "Message #general"}
EMAIL = {"role": "AXTextField", "title": "Email address"}
PAGE = {"role": "AXWebArea", "title": "New Tab"}
RESULT = {"n": 1, "role": "AXLink", "title": "Gaming channels", "x": 40, "y": 40, "w": 200, "h": 20}
LAG, REPORT_AT, SETTLED = 0.2, 0.25, 0.5  # the real 1.2, 1.5 and 1.8 s, shorter

ONE_LINE = 'press cmd+l\ntype "gaming category channel\\n"\ndone "searched"\n'
WITH_WAIT = 'press cmd+t\nwait 50\ntype "gaming category channel\\n"\ndone "searched"\n'
OWN_RETURN = 'press cmd+l\ntype "gaming"\npress return\ndone "searched"\n'


async def replay(monkeypatch, script, focus, *, settles=True, before=PAGE):
    """`focus`: what has focus after each line that moves it. The stand-in
    client reports as the Mac app does: at once with the focus read before the
    line, which the brain drops as too early, then a settled report."""
    for key in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("FREEFALL_FAKE_ANSWERS", json.dumps({"risk": 0.1, "step_done": 1.0}))
    monkeypatch.setattr(dispatch, "FOCUS_REPORT_LAG_S", LAG)
    monkeypatch.setattr(dispatch, "FOCUS_SETTLED_S", SETTLED)
    monkeypatch.setattr("freefall.server.session.get_provider", lambda *_: FakeProvider(script=[script]))
    as_brain_host(monkeypatch, "macos")
    ran, asked, late = [], [], []
    async with client(decider="fake", platform="macos") as (ws, s):
        if settles:
            s.capabilities.add("focus.settled")
        await send(ws, "ax.elements", **payload())
        await send(ws, "client.state", held=[], frontmost_app="FixtureApp", ax_focus=dict(before))
        await asyncio.sleep(0.05)

        async def settled(cmd_id):
            await asyncio.sleep(REPORT_AT)
            await send(ws, "client.state", held=[], frontmost_app="FixtureApp", ax_focus=dict(focus, after_cmd=cmd_id))

        await send(ws, "input.text.append", text="Search for gaming category channel")
        async with asyncio.timeout(10):
            while True:
                event = json.loads(await ws.recv())
                kind, data = event["type"], event["data"]
                if kind == "computer.commands":
                    for c in data["cmds"]:
                        ran.append(c["line"])
                        await send(ws, "computer.command.results", results=[dict(cmd_id=c["cmd_id"], at=1, ok=True)])
                        if c["line"] == "press return":  # the results page: a done needs a change to show for it
                            await ws.send(frame(18, "navy"))
                            await send(ws, "ax.elements", **payload(RESULT, table="t2", seq=18))
                        if not c["line"].startswith("wait") and focus is not None:
                            early = dict(before, after_cmd=c["cmd_id"])
                            await send(ws, "client.state", held=[], frontmost_app="FixtureApp", ax_focus=early)
                            for task in late:
                                task.cancel()  # a newer line replaces the report of the one before
                            late.append(asyncio.create_task(settled(c["cmd_id"])))
                elif kind == "confirm.request":
                    asked.append(data["summary"])
                    await send(ws, "confirm.reply", confirm_id=data["confirm_id"], approved=False)
                elif kind == "task.updated" and data.get("state") in ("done", "failed", "stopped", "cancelled"):
                    for task in late:
                        task.cancel()
                    return ran, asked


def run(monkeypatch, *a, **kw):
    return asyncio.run(replay(monkeypatch, *a, **kw))


@pytest.mark.parametrize("script", [ONE_LINE, WITH_WAIT, OWN_RETURN], ids=["one-line", "with-a-wait", "own-return"])
def test_a_search_in_the_address_bar_runs_without_a_question(monkeypatch, script):
    ran, asked = run(monkeypatch, script, ADDRESS)
    assert asked == []
    assert ran == script.splitlines()


@pytest.mark.parametrize("script", [ONE_LINE, WITH_WAIT, OWN_RETURN], ids=["one-line", "with-a-wait", "own-return"])
@pytest.mark.parametrize("focus", [MESSAGE, EMAIL], ids=["chat-box", "form-field"])
def test_any_other_field_still_asks(monkeypatch, script, focus):
    ran, asked = run(monkeypatch, script, focus)
    assert asked, ran
    assert "press return" not in ran and not any("category" in line for line in ran)


def test_no_settled_report_still_asks(monkeypatch):
    ran, asked = run(monkeypatch, ONE_LINE, None)
    assert asked and ran == ["press cmd+l"]


def test_a_client_that_sends_no_settled_report_asks_at_once_as_before(monkeypatch):
    ran, asked = run(monkeypatch, ONE_LINE, ADDRESS, settles=False)
    assert asked and ran == ["press cmd+l"]


def test_the_early_report_never_counts(monkeypatch):
    """Focus was in the address bar before Cmd+L and is in a chat box after
    it: the report read too early must not let the line run."""
    ran, asked = run(monkeypatch, ONE_LINE, MESSAGE, before=ADDRESS)
    assert asked and ran == ["press cmd+l"]
