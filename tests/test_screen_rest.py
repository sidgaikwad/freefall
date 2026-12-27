"""The Mac app reads the screen only while something needs it. While it rests
it reports a hold with the reason "idle" (ScreenRest.swift), so nothing is
planned or shown on the last picture. A task wakes it with its Thinking label;
an outside tool (MCP) that asks for a picture or an action must wake it too."""

import asyncio
import json

import pytest
from test_frames_held import HELD, state
from test_server import client, frame, send

from freefall.server.session import SCREEN_RESTS


async def app(ws, wakes=True):
    """The app: on Thinking it reads again (hold gone, then a new frame)."""
    labels = []
    async for raw in ws:
        if isinstance(raw, bytes):
            continue
        event = json.loads(raw)
        if event["type"] != "computer.label.updated":
            continue
        labels.append(event["data"]["label"])
        if labels[-1] == "Thinking" and wakes:
            await state(ws)
            await ws.send(frame(seq=18))
            await send(ws, "media.frame.meta", seq=18, display=7)
        if labels[-1] == "Listening":
            return labels
    return labels


def test_an_outside_observe_wakes_the_resting_app_and_gets_a_new_frame():
    async def run():
        async with client("background") as (ws, s):
            await state(ws, frames_held=SCREEN_RESTS, frames_held_since=1.0)
            old = s.ring.newest().seq
            reader = asyncio.create_task(app(ws))
            seen = await asyncio.wait_for(s.call("observe"), 5)
            assert seen["seq"] == 18 != old
            assert await asyncio.wait_for(reader, 3) == ["Thinking", "Listening"]
            assert s.status == "Listening"

    asyncio.run(run())


def test_an_app_that_does_not_wake_is_refused_and_the_label_goes_back():
    async def run():
        async with client("background") as (ws, s):
            await state(ws, frames_held=SCREEN_RESTS, frames_held_since=1.0)
            reader = asyncio.create_task(app(ws, wakes=False))
            await s.wake_screen(timeout=0.1)
            with pytest.raises(ValueError, match="not sending the screen"):
                await s.fresh()
            assert await asyncio.wait_for(reader, 3) == ["Thinking", "Listening"]

    asyncio.run(run())


def test_any_other_hold_is_not_woken():
    async def run():
        async with client("background") as (ws, s):
            await state(ws, frames_held=HELD, frames_held_since=1.0)
            before = s.status
            await s.wake_screen()
            assert s.status == before
            with pytest.raises(ValueError, match="not sending the screen"):
                await s.call("observe")

    asyncio.run(run())
