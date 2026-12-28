# Review: Friday plans a trip to Paris

**Calls made.** One task only, told as a conversation: 32 real steps, Google Flights, Google Hotels, Google Calendar and Notes. The screen is always the real recording. Only what is around it is made: the glass slab, the light, the glass bar, the titles and the glass name.

**Changed from the raw recording.**
- Waits are shortened, and the film says so at the start.
- A few moments are cut out: where Friday asked for Allow, and where a first try went wrong.
- Private things are filled in: other calendar events, the account's name and picture.
- The three cards in "look up my flights and my hotel" are stills from the same recording.

**Measured.** `hyperframes check` has no errors. Frames taken twice are identical. The text in the footage was read twice a second and shows no names, emails or other events. Loudness and peak were measured on the finished file.

**Only looked at, not measured.** Camera framing and pacing, on stills.

**Nobody has listened to it.** The words were read back by a speech recogniser; the mix was measured, not heard.

**Warnings kept.**
- 30 captions with blurred glass behind them: the finished file was looked at from start to end for black frames.
- The step number 16 is on screen for a third of a second: that is how fast she took the step.

**Weakest shot.** The first sentence: the desktop is empty until the browser opens, so it is mostly wallpaper and her small bar.

**Rebuild.** `tools/edit.py`, `tools/build.py`, `tools/sound.py`, in that order, then `hyperframes render`.
