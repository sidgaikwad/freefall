# Review: Friday plans a trip to Paris

**Second version.** The first one had a neon background, a 3D glass slab, tilted screens, a step counter and a huge glass name. The user said it looked too AI and too big. All of that is gone.

**What it follows now.** Real demos of Mac apps, watched frame by frame: OpenAI "Introducing Skydive", "Hi, Sky", Linear Agent, Raycast, Wispr Flow, Screen Studio 4. What they share: the real screen, flat; a calm background; small text, one line at a time; a zoom only where something must be read; a small name at the end.

**Calls made.**
- The screen fills the film from edge to edge. The background is the desktop's own wallpaper.
- One zoom, 1.25 times, where the browser window just fills the width. Eight times in and out, one second each, still in between. The opening goes to 1.5 for her bar.
- Captions sit under her bar, on the wallpaper. They cover part of the browser only while the note is shown.
- No effects except soft clicks and typing where she clicks and types.

**Changed from the raw recording.**
- Waits are shortened, and the film says so at the start.
- A few moments are cut out: where Friday asked for Allow, and where a first try went wrong.
- Private things are filled in: other calendar events, the account's name and picture, the extension icons.
- The screen is 16:10 and the film 16:9, so 52 points of wallpaper are continued on each side (`tools/edges.py`). Nothing of an app is made up.

**Measured on the finished file.** 1920x1080, 30 fps, 2 min 29 s, -16.1 LUFS, peak -2.8 dB, no black frames. Its text was read twice a second: no names, emails or other events. A speech recogniser heard every line. `hyperframes check`: no errors, no warnings.

**Nobody has listened to it.** The mix was measured, not heard.

**Weakest shot.** The ninth request, about ten seconds long: the calendar stands still while it is spoken.

**Rebuild.** `tools/edges.py`, `tools/edit.py`, `tools/build.py`, `tools/sound.py`, in that order, then `hyperframes render`. `edges.py` needs numpy (Freefall's own `.venv` has it).
