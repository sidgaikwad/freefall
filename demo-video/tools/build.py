"""Writes the film (index.html and compositions/) from cues.json: the screen edge to edge, plain zooms, small captions.

The look follows what real Mac app demos do ("Introducing Skydive", "Hi, Sky"): the real screen, flat, with nothing
built around it; one line of small text at a time; a zoom only where something has to be read."""
import json, os, html
os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
Q = json.load(open('cues.json')); start, seg = Q['start'], Q['seg']; INTRO, END = Q['intro'], Q['end']
OUT = END; D = round(OUT + 4.6, 2)                                 # the desktop is empty again; the film ends
def T(n, src=None): a, b, s = seg[n]; return round(start[n] + ((src if src is not None else a) - a) / s, 3)
def r(x): return round(x, 3)

# ---- Camera: when, zoom, the top edge of what is seen (points). One zoom only: the browser's window then fills the
# width and nothing is cut off at the sides. One speed, one ease, and it stands still in between.
Y0, K, NEAR = 43, 1920 / 1616, 1.25                                 # the film shows 1616 x 909 points of the screen
CAM = [
 (T('ask1') + .5, 1.5, 346), (T('open') - .35, 1, Y0),                          # her bar, then the browser opens
 (T('ask2') + .5, NEAR, 217), (T('pick', 56.0) + .3, 1, Y0),                    # the list of flights
 (T('back') + .7, NEAR, 217), (T('sel') + .7, 1, Y0),                           # the way back
 (T('pull') + .1, NEAR, 217), (T('ask5') + 2.6, 1, Y0),                         # the first hotel
 (T('near', 348.4), NEAR, 217), (T('ask7') + .6, 1, Y0),                        # the Mercure, in the list and opened
 (T('cal') + .5, NEAR, 100), (T('calh') - .1, 1, Y0),                           # the calendar entry
 (T('week') + .3, NEAR, 217), (T('ask9') - .4, 1, Y0),                          # the week of the trip
 (T('noteh') + .1, NEAR, 140), (T('ask10') + .4, 1, Y0),                        # the note
]
def pose(z, top): return dict(x=r(960 - 960 * z), y=r(max(1080 - 1080 * z, -(top - Y0) * K * z)), scale=z)
cam = [f"tl.to('#cam',{json.dumps({**pose(z, top), 'duration': 1, 'ease': 'power2.inOut'})},{r(t)});" for t, z, top in CAM]
cam.append(f"tl.fromTo('#empty',{{opacity:0}},{{opacity:1,duration:.5,ease:'none'}},{r(OUT)});")

# ---- Captions: the words as they are said
SAY = [["Friday, find me flights from Mumbai to Paris,", "leaving on the fifth of March and coming back on the seventh."],
 ["Friday, select the six thirty flight with SAS.", "The first one leaves in the middle of the night."], ["Friday, yes, pick that one."], ["Friday, now find me a good hotel in Paris for those nights."],
 ["Friday, that one is too expensive.", "Do a new search for hotels near the Eiffel Tower under twenty thousand rupees a night."], ["Friday, open the Mercure and show me the details."],
 ["Friday, perfect. Add this hotel to my Google Calendar for those nights."], ["Friday, put my SAS flights to Paris in my Google Calendar too."],
 ["Friday, look up my flights and my hotel in the open tabs,", "then make a new note in my Notes app", "with a short plan for the whole trip and what to see each day."], ["Friday, that's perfect. Thank you."]]
ANS = [["Your Mumbai to Paris flights for the 5th to the 7th of March are up."], ["SAS at 11:10 in the morning is the cheapest."], ["Want me to pick that one?"], ["I'd go with the Pullman Paris Tour Eiffel, right by the tower,"], ["at 32,456 rupees."],
 ["Hotels near the Eiffel Tower under 20,000 rupees a night are on your screen,", "with the Mercure at 16,631 as my pick."], ["The Mercure near the Eiffel Tower is in your Google Calendar."], ["Both SAS flights are in your Google Calendar now."],
 ["Your Paris plan is in a new note in the Trips folder,", "with your flights, your hotel, and what to see each day."], ["You're welcome! Have a wonderful time in Paris."]]
assert len(SAY) == len(Q['you']) and len(ANS) == len(Q['fri'])
caps = []
for who, lines, times in (('you', SAY, Q['you']), ('fri', ANS, Q['fri'])):
    for chunks, (t, d) in zip(lines, times):
        w = [len(c) + (6 if c[-1] in '.,' else 0) for c in chunks]; tot = sum(w) - (6 if chunks[-1][-1] in '.,' else 0); x = t
        for c, k in zip(chunks, w): e = min(t + d, x + d * k / tot); caps.append([who, c, x, e]); x = e
caps.sort(key=lambda c: c[2])
for i, c in enumerate(caps):
    nxt = caps[i + 1][2] if i + 1 < len(caps) else 999
    c[3] = nxt if nxt - c[3] < .12 else min(c[3] + .42, nxt - .04)
cap_html = '\n'.join(f'      <div class="clip cap {w}" id="cap{i:02d}" data-start="{r(a)}" data-duration="{r(b - a)}" data-track-index="0"><p><i></i>{html.escape(c, quote=False)}</p></div>' for i, (w, c, a, b) in enumerate(caps))

HEAD = '<!doctype html>\n<html lang="en">\n  <head><meta charset="UTF-8" /></head>\n  <body>\n    <template id="{0}-template">\n      <div id="root" data-composition-id="{0}" data-start="0" data-duration="{1}" data-width="1920" data-height="1080">\n'
FONT = "@font-face{font-family:'Inter Film';src:url('assets/fonts/inter-latin.woff2') format('woff2');font-weight:100 900}"
def comp(name, style, body, js=''):
    open(f'compositions/{name}.html', 'w').write(HEAD.format(name, D) + f"        <style>{FONT}\n#root{{position:absolute;inset:0;width:1920px;height:1080px;overflow:hidden;font-family:'Inter Film',Inter,sans-serif;color:#fff}}\n{style}</style>\n{body}\n        <script>(()=>{{const tl=gsap.timeline({{paused:true}});{js}window.__timelines=window.__timelines||{{}};window.__timelines['{name}']=tl}})()</script>\n      </div>\n    </template>\n  </body>\n</html>\n")
comp('captions', """.cap{position:absolute;left:0;right:0;top:1021px;height:48px;display:flex;justify-content:center}
.cap p{display:flex;align-items:center;height:48px;padding:0 18px;border-radius:10px;background:rgba(20,23,15,.86);font-size:28px;font-weight:480;letter-spacing:-.01em;white-space:nowrap}
.cap i{display:none} .fri i{display:block;width:22px;height:22px;margin-right:11px;background:url('assets/img/star.svg') center/contain no-repeat}""", cap_html)
open('assets/img/star.svg', 'w').write('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 34 34"><path fill="#fff" d="M0 17Q15.4 15.6 17 1 18.600 15.600 34 17 18.600 18.400 17 33 15.400 18.400 0 17Z"/></svg>')

# ---- Words of the opening and the ending: small, on the empty desktop, no movement
comp('titles', """.t{position:absolute;left:0;right:0;text-align:center;opacity:0}
.a{font-size:52px;font-weight:560;letter-spacing:-.025em} .b{font-size:28px;font-weight:460;letter-spacing:-.01em}
#t1{top:470px} #t2{top:548px} #t3{top:1028px}
#t4{top:474px;display:flex;justify-content:center;align-items:center;gap:20px;font-size:76px;font-weight:600;letter-spacing:-.035em} #t4 img{width:52px;height:52px} #t5{top:582px}""",
     '''        <div class="t a" id="t1">This is Friday.</div>
        <div class="t b" id="t2">She works your Mac when you ask her to.</div>
        <div class="t b" id="t3">Real screen recording. Waits are shortened.</div>
        <div class="t" id="t4"><img src="assets/img/star.svg" alt="" /><span>Friday</span></div>
        <div class="t b" id="t5">Just say her name.</div>''',
     f"""const on=(s,t)=>tl.to(s,{{opacity:1,duration:.4,ease:'none'}},t),off=(s,t)=>tl.to(s,{{opacity:0,duration:.3,ease:'none'}},t);
on('#t1',.1);on('#t2,#t3',.5);off('#t1,#t2,#t3',{r(INTRO - .2)});on('#t4',{r(OUT + .7)});on('#t5',{r(OUT + 1.4)});""")

# ---- Sound: only what the hand on the mouse and the keys would make
def sfx(i, f, t, v, d): return f'      <audio id="fx{i:02d}" src="assets/sfx/{f}.mp3" data-start="{r(t)}" data-duration="{d}" data-volume="{v}" data-track-index="{20 + i % 4}"></audio>'
FX = [('click-soft', T(n, s), .4, .36) for n, s in [('pick', 56.0), ('sel', 88.9), ('filt', 137.3), ('filt', 140.4), ('filt', 149.4), ('merc', 560.9), ('cal', 637.4), ('look', 661.6), ('ev1', 684.6), ('ev2', 705.4), ('gath', 870.6), ('gath', 876.9), ('note', 884.0)]]
FX += [('typing', T('cal') + .05, .2, .9), ('typing', T('type') + .5, .2, 1.2), ('typing', T('noteh', 893.75), .24, 1.4)]
FX.sort(key=lambda f: f[1]); fx = '\n'.join(sfx(i, *f) for i, f in enumerate(FX))
json.dump({'D': D, 'OUT': OUT}, open('film.json', 'w'))

open('index.html', 'w').write(f'''<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=1920, height=1080" />
    <title>Friday plans a trip to Paris</title>
    <script src="assets/lib/gsap.min.js"></script>
    <style>
      * {{ margin: 0; padding: 0; box-sizing: border-box; }}
      html, body {{ width: 1920px; height: 1080px; overflow: hidden; background: #5f7f2c; }}
      #root {{ position: relative; width: 1920px; height: 1080px; overflow: hidden; background: #5f7f2c; }}
      #cam {{ position: absolute; left: 0; top: 0; width: 1920px; height: 1080px; transform-origin: 0 0; background: url('assets/img/desk.jpg') center/cover; }}
      #cam video {{ position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }}
      #empty {{ position: absolute; inset: 0; opacity: 0; background: url('assets/img/desk-end.jpg') center/cover; }}
    </style>
  </head>
  <body>
    <div id="root" data-composition-id="main" data-start="0" data-duration="{D}" data-width="1920" data-height="1080">
      <div id="cam" data-layout-allow-overflow>
        <video id="screen" class="clip" src="assets/footage/screen.mp4" muted playsinline data-start="{INTRO}" data-duration="{r(OUT + .8 - INTRO)}" data-track-index="0"></video>
      </div>
      <div id="empty"></div>
      <div id="s-captions" data-composition-id="captions" data-composition-src="compositions/captions.html" data-start="0" data-duration="{D}" data-track-index="1" data-track-kind="captions" style="position:absolute;inset:0;z-index:2"></div>
      <div id="s-titles" data-composition-id="titles" data-composition-src="compositions/titles.html" data-start="0" data-duration="{D}" data-track-index="2" data-track-kind="graphics" style="position:absolute;inset:0;z-index:3"></div>
      <audio id="a-you" src="assets/audio/you.wav" data-start="0" data-duration="{D}" data-volume="1" data-track-index="10"></audio>
      <audio id="a-friday" src="assets/audio/friday.wav" data-start="0" data-duration="{D}" data-volume="1" data-track-index="11"></audio>
      <audio id="a-music" src="assets/audio/music.wav" data-start="0" data-duration="{D}" data-volume="1" data-track-index="12"></audio>
{fx}
    </div>
    <script>
      const tl = gsap.timeline({{ paused: true }});
      {chr(10).join('      ' + c for c in cam).strip()}
      window.__timelines = window.__timelines || {{}};
      window.__timelines['main'] = tl;
    </script>
  </body>
</html>
''')
print(f'{D} s, {len(caps)} captions, {len(CAM)} camera moves, {len(FX)} effects')
