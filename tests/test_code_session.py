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

from freefall.brain.loop import SEND_CODE_ASK, SEND_CODE_ONCE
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


sessions, remembered = [], []  # of the runs below, newest last


def session_run(monkeypatch, approved, **create):
    seen = []
    planner(monkeypatch, [["open " + quote(LIST)], ["press return", 'done "sent"'], ['done "sent"']], seen)

    async def run():
        create.setdefault("capabilities", ["ax.elements"])
        async with client(mode="background", platform="macos", **create) as (ws, s):
            w = started(s, ws)
            await consent(ws)
            await asyncio.sleep(0.05)
            await s.call("set_mode", mode="drive")
            sessions.append(s)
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
                    remembered.append(e["data"].get("remember"))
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


# The yes the Mac app remembers (SafetyGate.code_send): only for writing and
# sending the message the user asked to give to Claude.

TELL = "open a new cloud session and tell it to say hi"


def told(*lines, task=TELL, allowed=True, front="Claude", draft="", risky=True, focus=None, answers=(True,) * 5, **cfg):
    """One turn with these lines in the Claude app: the reasons it asked for."""
    script = ["".join(f"{line}\n" for line in lines), 'done "ok"\n']
    brain, _, asked, _ = _brain(script, answers=answers, confirmations=True, **cfg)
    brain.gate.code_send = allowed
    brain.gate.decider.answers["risk"] = 4 if risky else 0  # "send it" scores every line of the task
    brain._code_session, brain._code_draft = bool(draft), draft
    brain.frontmost_app = lambda: front
    if focus is not None:
        brain._focused = lambda: focus
    asyncio.run(brain.run(task))
    return [why for _, why in asked]


def test_a_remembered_yes_covers_a_new_session_and_a_follow_up():
    assert told("press return", draft="link") == []
    assert told('type "make an image"', "press return", task="tell it to make an image and send it") == []
    assert told('type "make an image"', "press return", task="ask Claude for an image", risky=False) == []


def test_the_first_time_it_asks_and_says_that_it_asks_only_once():
    assert told("press return", draft="link", allowed=False) == [SEND_CODE_ONCE]
    assert told('type "make an image"', "press return", allowed=False)[-1] == SEND_CODE_ONCE
    assert told("press return", draft="link", allowed=None) == [SEND_CODE_ASK]  # a client that cannot keep it


@pytest.mark.parametrize("line", ["press cmd+return", "press space", 'type "yes\\n"', "click 40 40", "press shift+return"])
def test_what_may_answer_claude_code_still_asks(line):
    assert told(line, draft="link") != []


def test_a_return_with_no_message_of_ours_waiting_still_asks():
    assert told("press return") != []
    assert told('type "hi"', "press return", "press return") != []  # the second may answer what Claude Code asks
    assert told('type "hi"', "click 40 40", "press return") != []  # the click may have opened another session


def test_it_needs_a_request_to_tell_claude_and_claude_in_front():
    assert told('type "hi"', "press return", task="scroll down and read it to me") != []
    assert told('type "hi"', "press return", front="Messages", task="tell Claude hi") != []
    assert told('type "hi"', "press return", background=True) != []


@pytest.mark.parametrize("secret", ["4242 4242 4242 4242", "sk-ant-api03-abcdefghijklmnopqrstuvwxyz0123456789"])
def test_a_card_number_or_a_key_still_asks(secret):
    assert told(f'type "{secret}"', "press return", task="tell Claude this") != []


def test_an_unknown_focus_is_fine_only_for_the_session_just_opened():
    """The Claude app can show a terminal, where Return runs a line."""
    terminal = [{"role": "AXTextArea", "title": "Terminal input"}]
    assert told("press return", draft="link", focus=[]) == []
    assert told('type "ls"', "press return", focus=[]) != []
    assert told('type "ls"', "press return", focus=terminal) != []
    assert told("press return", draft="link", focus=terminal) != []


def test_a_second_message_in_one_task_asks():
    """Public #95: a model that did not see its message go sends it again."""
    brain, _, asked, _ = _brain(
        ['type "hi"\npress return\n', 'type "hi"\npress return\n', 'done "ok"\n'], answers=(True,) * 5
    )
    brain.gate.code_send = True
    brain.frontmost_app = lambda: "Claude"
    asyncio.run(brain.run(TELL))
    assert asked and all("sends again" in why for _, why in asked)


@pytest.mark.parametrize("names, sends", [(("Send",), True), (("Allow once",), False), (("Send and run",), False), ((), False)])
def test_only_the_button_named_send_is_a_send(names, sends):
    brain, *_ = _brain([""])
    brain.gate.code_send, brain._code_draft, brain.task = True, "link", TELL
    brain.frontmost_app = lambda: "Claude"
    el = {"role": "AXButton", **({"title": names[0]} if names else {})}
    cmd = Command("el_press", {"element_id": 39, "element": el}, "press #39")
    assert brain._code_step(cmd) == ("send" if sends else None)


KEEPS = ["ax.elements", "confirm.remember"]  # what the Mac app says


def test_the_session_keeps_the_yes_and_tells_the_app(monkeypatch):
    asks, lines = session_run(monkeypatch, approved=True, capabilities=KEEPS)
    assert asks[-1] == SEND_CODE_ONCE and remembered[-1] == "code_send" and "press return" in lines
    assert sessions[-1].code_send is True


def test_a_no_is_not_remembered(monkeypatch):
    asks, lines = session_run(monkeypatch, approved=False, capabilities=KEEPS)
    assert asks[-1] == SEND_CODE_ONCE and "press return" not in lines and sessions[-1].code_send is False


def test_a_yes_from_before_sends_without_a_question(monkeypatch):
    asks, lines = session_run(monkeypatch, approved=False, capabilities=KEEPS, code_send_allowed=True)
    assert asks == [] and "press return" in lines


def test_only_the_app_that_started_the_brain_can_say_so():
    async def kept(**create):
        async with client(capabilities=KEEPS, code_send_allowed=True, **create) as (_, s):
            return s.code_send

    assert asyncio.run(kept()) is True
    assert asyncio.run(kept(owner_token=None)) is None
