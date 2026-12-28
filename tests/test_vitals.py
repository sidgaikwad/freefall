""" "Check my computer vitals": read on this Mac and said, with no model and no
screen frame. The numbers are faked; no command of macOS runs."""

import asyncio

import pytest
from brain_host import as_brain_host
from test_drive_ask import ack, planner, started
from test_server import client, send

from freefall import vitals
from freefall.brain.prompt import system_prompt

NOW = {"memory": 74, "processor": 9, "graphics": 23, "battery": 60, "plugged": False, "disk": 216}
WHOLE = (
    "Your Mac is doing fine. Memory is at 74 percent, processor at 9 percent and graphics at 23 percent. "
    "Battery is at 60 percent. You have 216 gigabytes of disk space free."
)


@pytest.fixture(autouse=True)
def _mac(monkeypatch):
    as_brain_host(monkeypatch, "macos")
    monkeypatch.setattr(vitals, "read", lambda parts="all": {k: v for k, v in NOW.items() if parts == "all" or k in parts})


@pytest.mark.parametrize(
    "text, parts",
    [
        ("check my computer vitals", "all"),
        ("Oh, check my computer's vitals.", "all"),
        ("How is my Mac doing?", "all"),
        ("system status", "all"),
        ("what's my RAM usage", "memory"),
        ("can you tell me my CPU and GPU usage", "processor graphics"),
        ("how much battery do I have left", "battery"),
        ("how much space is left on my mac", "disk"),
        ("what is RAM", None),
        ("free up my disk space", None),
        ("how much space is this", None),
        ("charge my card", None),
        ("check my email", None),
        ("check my computer", None),
        ("check my computer vitals and send them to Claude", None),
        ("", None),
    ],
)
def test_what_counts_as_asking(text, parts):
    assert vitals.asked(text) == parts


def test_only_what_was_asked_is_said():
    assert vitals.sentence() == WHOLE
    assert vitals.sentence("battery") == "Battery is at 60 percent."
    assert vitals.words({}) == "I couldn't read that on this Mac."


def test_what_needs_care_is_said_instead_of_fine():
    said = vitals.words({**NOW, "memory": 95, "battery": 12})
    assert "fine" not in said and said.endswith("Plug it in soon and memory is nearly full, so close an app you don't need.")
    assert "Plug" not in vitals.words({**NOW, "battery": 12, "plugged": True})


def ask(monkeypatch, text, **create):
    seen = []
    planner(monkeypatch, [['done "ok"']] * 3, seen)

    async def run():
        async with client(mode="background", platform="macos", **create) as (ws, s):
            w = started(s, ws)
            await send(ws, "input.text.append", text=text)
            said = []
            while True:
                e = await w.until_any("say", "task.updated", "computer.commands", timeout=10)
                if e["type"] == "say":
                    said.append(e["data"]["text"])
                elif e["type"] == "computer.commands":
                    for cmd in e["data"]["cmds"]:
                        await ack(ws, cmd)
                elif e["data"]["state"] == "done":
                    return said, e["data"]["notes"], seen

    return asyncio.run(run())


def test_answered_with_no_model_and_no_picture(monkeypatch):
    said, notes, seen = ask(monkeypatch, "check my computer vitals")
    assert said == [WHOLE] and notes[-1] == WHOLE and seen == []


def test_another_client_may_be_another_computer(monkeypatch):
    said, _, seen = ask(monkeypatch, "check my computer vitals", owner_token=None)
    assert said == [] and len(seen) == 1 and WHOLE not in str(seen)


def test_a_longer_request_gets_the_numbers(monkeypatch):
    said, _, seen = ask(monkeypatch, "check my computer vitals and send them to Claude")
    assert said == [] and WHOLE in str(seen[0])


def test_the_prompt_asks_for_speech_only_when_it_is_heard():
    quiet, heard = system_prompt(platform="macos"), system_prompt(platform="macos", spoken=True)
    assert "hears you" in heard and "hears you" not in quiet
    assert "write the answer in full" in quiet and "write the answer in full" not in heard
    assert system_prompt(guide=True, spoken=True) == system_prompt(guide=True)
