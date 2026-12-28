"""A new Claude Code session with a message in it: `open "claude code: ..."`.

The planner writes the message in plain text; the client gets the Claude app's
own link, which writes it in a new session and does not send it. Sending it is
a Return of its own, and that always asks. No app is opened: real WebSocket
frames against a scripted planner."""

import asyncio

import pytest

from brain_host import as_brain_host
from test_drive_ask import ack, consent, planner, started
from test_repeat_sends import _brain
from test_server import client, frame, send

from freefall.brain.loop import SEND_CODE_ASK
from freefall.brain.prompt import system_prompt
from freefall.commands import Command, Rejected, parse_line, quote
from freefall.open_links import code_message
from freefall.safety.gate import Verdict
from freefall.server.dispatch import as_sent

OPENED = dict(open="draft", opened_app="Claude", via="workspace")
LIST = "claude code: Summarize these one by one: 1. a/b 2. c/d"
LINK = "claude://code/new?q=Summarize%20these%20one%20by%20one%3A%201.%20a%2Fb%202.%20c%2Fd"


@pytest.fixture(autouse=True)
def _mac_brain(monkeypatch):
    as_brain_host(monkeypatch, "macos")


@pytest.mark.parametrize(
    "text, link",
    [
        (LIST, LINK),
        ("cloud code session: hi", "claude://code/new?q=hi"),  # as speech recognition writes it
        ("Claude-Code: a\n& b?folder=/x", "claude://code/new?q=a%0A%26%20b%3Ffolder%3D%2Fx"),
        ("claude code:", "claude://code/new"),
    ],
)
def test_the_message_becomes_the_link(text, link):
    cmd = parse_line("open " + quote(text))
    assert isinstance(cmd, Command) and as_sent(cmd).args["text"] == link


@pytest.mark.parametrize(
    "text",
    [
        LINK,
        "claude://code/continue?session=last",
        "claude://login/google-auth?code=1",
        "claude code: " + "x" * 2001,
        "claude code: a\x07b",
    ],
)
def test_no_other_link_of_that_app_and_no_message_it_would_cut(text):
    assert isinstance(parse_line("open " + quote(text)), Rejected)


def test_an_app_name_stays_an_app_name():
    for name in ("Claude", "claude code", "Visual Studio Code"):
        assert code_message(name) is None and as_sent(parse_line("open " + quote(name))).args["text"] == name


def test_the_planner_is_told_on_a_mac_client_only():
    assert 'open "claude code: MESSAGE"' in system_prompt(app_client=True, platform="macos")
    assert "claude code" not in system_prompt(app_client=True, platform="windows")
    assert "claude code" not in system_prompt(platform="macos")


def session_run(monkeypatch, approved):
    seen = []
    planner(monkeypatch, [["open " + quote(LIST)], ["press return", 'done "sent"'], ['done "sent"']], seen)

    async def run():
        async with client(mode="background", capabilities=["ax.elements"], platform="macos") as (ws, s):
            w = started(s, ws)
            await consent(ws)
            await asyncio.sleep(0.05)
            await s.call("set_mode", mode="drive")
            s.confirmations = False  # it asks even then

            async def pictures():
                for seq in range(18, 80):
                    await ws.send(frame(seq=seq, color="gray" if seq % 2 else "white"))
                    await send(ws, "media.frame.meta", seq=seq, display=7)
                    await asyncio.sleep(0.1)

            pump = asyncio.create_task(pictures())
            asks, lines = [], []
            await send(ws, "input.text.append", text="open these in a new claude code session and summarize them")
            while True:
                e = await w.until_any("computer.commands", "confirm.request", "task.updated", timeout=10)
                if e["type"] == "confirm.request":
                    asks.append(e["data"]["summary"])
                    await send(ws, "confirm.reply", confirm_id=e["data"]["confirm_id"], approved=approved)
                elif e["type"] == "computer.commands":
                    c = e["data"]["cmds"][0]
                    lines.append(c["line"])
                    await ack(ws, c, observed=OPENED if c["line"].startswith("open") else None)
                    await send(
                        ws,
                        "client.state",
                        held=[],
                        frontmost_app="Claude",
                        pointer={"x": 10, "y": 10},
                        drive_consent=True,
                        ax_focus={"role": "AXTextArea", "title": "", "after_cmd": c["cmd_id"]},
                    )
                elif e["data"].get("state") in ("done", "stopped"):
                    break
            pump.cancel()
            return asks, lines

    return asyncio.run(run())


def test_the_message_is_sent_only_after_a_yes(monkeypatch):
    asks, lines = session_run(monkeypatch, approved=True)
    assert lines[0] == f'open "{LINK}"' and "press return" in lines
    assert asks[-1] == SEND_CODE_ASK


def test_a_no_sends_nothing(monkeypatch):
    asks, lines = session_run(monkeypatch, approved=False)
    assert asks[-1] == SEND_CODE_ASK and "press return" not in lines


@pytest.mark.parametrize(
    "line, asks",
    [
        ("press return", True),
        ("press cmd+return", True),
        ("press space", True),
        ('type "yes\\n"', True),
        ("click 40 40", True),  # nothing names what is there
        ('type "one more thing"', False),
        ("press cmd+l", False),
        ("scroll 0 200", False),
    ],
)
def test_in_the_claude_app_every_way_to_send_asks(line, asks):
    brain, _, asked, _ = _brain([f"{line}\n", 'done "ok"\n'], answers=[True])
    brain._code_session = True
    brain.frontmost_app = lambda: "Claude"
    asyncio.run(brain.run("summarize these repositories"))
    assert [why for _, why in asked] == ([SEND_CODE_ASK] if asks else [])


def test_another_app_asks_as_before():
    brain, _, asked, _ = _brain(["press return\n", 'done "ok"\n'])
    brain._code_session = True
    brain.frontmost_app = lambda: "Notes"
    asyncio.run(brain.run("write a note"))
    assert asked == []


def test_it_asks_once_when_it_sends_and_not_when_it_opens():
    """ "Send them to a new session" scores every open of the task as risky."""
    brain, *_ = _brain([""])
    risky = Verdict("confirm", "risk 1.00 >= 0.6", 1.0)
    opens = as_sent(parse_line("open " + quote(LIST)))
    assert brain._code_session_verdict(opens, risky).action == "allow"
    assert brain._code_session_verdict(parse_line('open "https://example.com"'), risky) == risky
    always = Verdict("confirm", "always asks: a payment", force=True)
    assert brain._code_session_verdict(opens, always) == always


def test_in_background_mode_the_app_in_front_does_not_excuse_it():
    """Background keys go to the Claude app while another app is in front."""
    brain, _, asked, _ = _brain(["press return\n", 'done "ok"\n'], answers=[True], background=True)
    brain._code_session = True
    brain.frontmost_app = lambda: "Google Chrome"
    asyncio.run(brain.run("summarize these repositories"))
    assert [why for _, why in asked] == [SEND_CODE_ASK]


def test_a_correction_still_asks_about_the_message_that_waits():
    """ "No, the second one": the task that goes on is a new one."""
    first, *_ = _brain([""])
    first._code_session = True
    brain, _, asked, _ = _brain(["press return\n", 'done "ok"\n'], answers=[True])
    brain.carry_sends(first)
    brain.frontmost_app = lambda: "Claude"
    asyncio.run(brain.run("the second one (about: summarize these repositories)"))
    assert [why for _, why in asked] == [SEND_CODE_ASK]
