"""Writes the film (index.html and compositions/) from cues.json: camera, captions, step counter, titles, sound."""
import json, os, html
os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
Q = json.load(open('cues.json')); start, seg = Q['start'], Q['seg']; INTRO, END = Q['intro'], Q['end']
OUT = END + .35; D = round(OUT + 8.05, 2)                          # the glass word begins; the film ends
def T(n, src=None): a, b, s = seg[n]; return round(start[n] + ((src if src is not None else a) - a) / s, 3)
def r(x): return round(x, 3)

# ---- Camera: when, how long, zoom, the point of the screen in the middle (points), tilt x, tilt y
CAM = [
 (4.25, 1.65, .92, 756, 475, 7, -13), (5.95, 1.5, 3.4, 756, 824, 7, -10), (9.3, 3.3, .96, 756, 475, 3, 8), (T('open', 16.6), 1.5, 1.0, 756, 475, 0, 0),
 (T('list') + .1, 1.6, 1.52, 756, 610, 1.5, -3), (T('ask2') + .7, 2.2, 1.7, 756, 705, 0, 0),
 (T('pick') + .9, 1.3, 1.12, 756, 470, 2, 6), (T('back') + .5, 1.5, 1.42, 800, 455, 0, -2.5),
 (T('sel') + .5, 1.3, 1.58, 756, 350, 0, 2.5), (T('ask4') + .5, 3.2, .97, 756, 475, 3, -9),
 (T('tabs') + .5, 1.3, 1.12, 700, 460, 0, 3), (T('filt') + 1.9, 1.3, 1.45, 590, 520, 0, -2), (T('pull') - .1, 1.4, 1.68, 700, 400, 0, 2),
 (T('ask5') + 2.5, 3.6, 1.3, 700, 440, 2, -5), (T('type') - .1, 1.1, 1.28, 640, 330, 0, 0), (T('near') + .2, 1.4, 1.3, 640, 480, 0, 3), (T('near', 348.4), 1.5, 1.86, 520, 470, 0, 0),
 (T('ask6') - .1, 1.3, 1.02, 740, 475, 2, 7), (T('merc') + .6, 1.8, 1.5, 700, 440, 0, -2), (T('merc', 563.5), 1.4, 1.74, 690, 390, 0, 0),
 (T('ask7') + .4, 3.0, 1.0, 756, 475, 3, -8), (T('cal') + .9, 1.4, 1.62, 560, 340, 0, 2), (T('calh') - .15, 1.4, 1.42, 756, 640, 0, 0),
 (T('ask8') + .2, 3.0, .98, 756, 475, 3, 8), (T('look') - .1, 1.0, 1.2, 756, 420, 0, 0), (T('ev1') - .1, 1.2, 1.62, 560, 340, 0, -2),
 (T('ev1s') - .1, 1.1, 1.2, 756, 560, 0, 2), (T('ev2') + .0, 1.1, 1.62, 560, 340, 0, -2), (T('ev2s') - .1, 1.0, 1.16, 800, 500, 0, 0), (T('week') + .1, 1.4, 1.72, 1050, 480, 0, -2),
 (T('ask9') - .8, 2.1, .66, 756, 430, 7, 0), (T('gath') - .75, 1.5, 1.04, 756, 475, 0, 0), (T('note') + .1, 1.4, 1.3, 756, 470, 0, 3), (T('noteh') - .3, 1.4, 1.72, 985, 450, 0, -2),
 (T('scroll') + .0, 1.6, 1.62, 985, 480, 0, 1), (T('ask10') + .3, 2.8, 1.0, 756, 475, 3, -7), (T('bye') + .2, 2.4, 1.3, 830, 555, 4, 6),
]
def pose(z, px, py, rx, ry): return dict(x=r((756 - px) * z), y=r((475 - py) * z), scale=z, rotationX=rx, rotationY=ry)
cam = [f"tl.set('#cam',{{x:0,y:900,scale:.6,rotationX:64,rotationY:-18,opacity:0}},0);", f"tl.to('#cam',{{opacity:1,duration:.3,ease:'none'}},4.25);"]
for i, (t, d, z, px, py, rx, ry) in enumerate(CAM):
    p = pose(z, px, py, rx, ry); nxt = CAM[i + 1][0] if i + 1 < len(CAM) else OUT - .15
    cam.append(f"tl.to('#cam',{json.dumps({**p, 'duration': r(d), 'ease': 'power4.out' if i == 0 else 'power3.inOut', 'overwrite': 'auto'})},{r(t)});")
    rest = nxt - (t + d)
    if rest > .8: q = pose(z * (1.022 if z > 1.1 else 1.012), px, py, rx * .8, ry * .72); cam.append(f"tl.to('#cam',{json.dumps({**q, 'duration': r(rest - .02), 'ease': 'sine.inOut'})},{r(t + d)});")
cam.append(f"tl.to('#cam',{{y:-260,scale:.34,rotationX:-38,rotationY:10,duration:1.25,ease:'power3.in'}},{r(OUT - .15)});tl.to('#cam',{{opacity:0,duration:.4,ease:'none'}},{r(OUT + .5)});")

# ---- The three things gathered for the note, as glass cards with the real pictures
c0 = T('ask9'); cards = []
for i, (k, at, x, ry) in enumerate([('flights', c0 + 1.35, -572, 30), ('hotel', c0 + 2.25, 0, 0), ('calendar', c0 + 3.25, 572, -30)]):
    cards += [f"tl.fromTo('#k-{k}',{{x:{x * 1.5:.0f},y:520,z:-300,rotationY:{ry * 2.2:.0f},rotationX:-24,opacity:0}},{{x:{x},y:0,z:{-120 if x else 170},rotationY:{ry},rotationX:0,opacity:1,duration:1.35,ease:'power4.out'}},{r(at)});",
              f"tl.to('#k-{k}',{{x:{x * .94:.0f},z:{-70 if x else 225},rotationY:{ry * .7:.1f},duration:{r(T('gath') - .75 - at - 1.36)},ease:'sine.inOut'}},{r(at + 1.36)});",
              f"tl.to('#k-{k}',{{x:{x * .12:.0f},y:40,z:-500,rotationY:0,scale:.5,opacity:0,duration:.95,ease:'power3.in'}},{r(T('gath') - .75 + i * .07)});"]
cards += [f"tl.to('#dim',{{opacity:.62,duration:1.4,ease:'power2.inOut'}},{r(c0 + .6)});tl.to('#dim',{{opacity:0,duration:.9,ease:'power2.inOut'}},{r(T('gath') - .5)});"]

# ---- Captions: the words as they are said
SAY = [["Friday, find me flights from Mumbai to Paris,", "leaving on the fifth of March and coming back on the seventh."],
 ["Friday, select the six thirty flight with SAS.", "The first one leaves in the middle of the night."], ["Friday, yes, pick that one."], ["Friday, now find me a good hotel in Paris for those nights."],
 ["Friday, that one is too expensive.", "Do a new search for hotels near the Eiffel Tower", "under twenty thousand rupees a night."], ["Friday, open the Mercure and show me the details."],
 ["Friday, perfect. Add this hotel to my Google Calendar", "for those nights."], ["Friday, put my SAS flights to Paris in my Google Calendar too."],
 ["Friday, look up my flights and my hotel in the open tabs,", "then make a new note in my Notes app", "with a short plan for the whole trip", "and what to see each day."], ["Friday, that's perfect. Thank you."]]
ANS = [["Your Mumbai to Paris flights for the 5th to the 7th of March are up."], ["SAS at 11:10 in the morning is the cheapest."], ["Want me to pick that one?"], ["I'd go with the Pullman Paris Tour Eiffel, right by the tower,"], ["at 32,456 rupees."],
 ["Hotels near the Eiffel Tower under 20,000 rupees a night", "are on your screen, with the Mercure at 16,631 as my pick."], ["The Mercure near the Eiffel Tower is in your Google Calendar."], ["Both SAS flights are in your Google Calendar now."],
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
cap_html = '\n'.join(f'      <div class="clip cap {w}" id="cap{i:02d}" data-start="{r(a)}" data-duration="{r(b - a)}" data-track-index="0"><div class="chip"><i></i><span>{html.escape(c, quote=False)}</span></div></div>' for i, (w, c, a, b) in enumerate(caps))
cap_js = ''.join(f"tl.fromTo('#cap{i:02d} .chip',{{opacity:0,y:{14 if caps[i - 1][3] != a or caps[i - 1][0] != w or not i else 0},scale:{.97 if caps[i - 1][3] != a or caps[i - 1][0] != w or not i else 1}}},{{opacity:1,y:0,scale:1,duration:.26,ease:'power3.out'}},{r(a)});" + (f"tl.to('#cap{i:02d} .chip',{{opacity:0,duration:.16,ease:'none'}},{r(b - .17)});" if not (i + 1 < len(caps) and abs(caps[i + 1][2] - b) < .01 and caps[i + 1][0] == w) else '') for i, (w, c, a, b) in enumerate(caps))

HEAD = '<!doctype html>\n<html lang="en">\n  <head><meta charset="UTF-8" /></head>\n  <body>\n    <template id="{0}-template">\n      <div id="root" data-composition-id="{0}" data-start="0" data-duration="{1}" data-width="1920" data-height="1080">\n'
FONT = "@font-face{font-family:'Inter Film';src:url('assets/fonts/inter-latin.woff2') format('woff2');font-weight:100 900}"
def comp(name, style, body, js):
    open(f'compositions/{name}.html', 'w').write(HEAD.format(name, D) + f"        <style>{FONT}\n#root{{position:absolute;inset:0;width:1920px;height:1080px;overflow:hidden;font-family:'Inter Film',Inter,sans-serif;color:#fff}}\n{style}</style>\n{body}\n        <script>(()=>{{const tl=gsap.timeline({{paused:true}});{js}window.__timelines=window.__timelines||{{}};window.__timelines['{name}']=tl}})()</script>\n      </div>\n    </template>\n  </body>\n</html>\n")
CHIP = "background:linear-gradient(180deg,rgba(26,34,46,.62),rgba(10,14,22,.70));backdrop-filter:blur(26px) saturate(1.5);box-shadow:0 18px 50px rgba(0,0,0,.42),inset 0 1px 0 rgba(255,255,255,.34),inset 0 0 0 1px rgba(255,255,255,.13),inset 0 -10px 22px rgba(255,255,255,.05);"
comp('captions', f""".cap{{position:absolute;left:0;right:0;bottom:66px;height:84px;display:flex;justify-content:center}}
.chip{{display:flex;align-items:center;gap:20px;height:84px;padding:0 40px 0 34px;border-radius:42px;font-size:37px;font-weight:560;letter-spacing:-.018em;white-space:nowrap;{CHIP}}}
.cap i{{flex:none;width:26px;height:26px;background:rgba(255,255,255,.92)}}
.you i{{width:24px;height:30px;-webkit-mask:url('assets/img/mic.svg') center/contain no-repeat;mask:url('assets/img/mic.svg') center/contain no-repeat;opacity:.72}}
.fri i{{width:34px;height:34px;background:#cfeeff;-webkit-mask:url('assets/img/star.svg') center/contain no-repeat;mask:url('assets/img/star.svg') center/contain no-repeat}}
.fri span{{color:#d9f2ff}}""", cap_html, cap_js)
open('assets/img/mic.svg', 'w').write('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 30"><rect x="7" y="1" width="10" height="17" rx="5"/><path d="M3 13v1a9 9 0 0 0 18 0v-1M12 23v6" fill="none" stroke="#000" stroke-width="2.4" stroke-linecap="round"/></svg>')
open('assets/img/star.svg', 'w').write('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 34 34"><path d="M0 17Q15.4 15.6 17 1 18.600 15.600 34 17 18.600 18.400 17 33 15.400 18.400 0 17Z"/><circle cx="17" cy="17" r="3.4"/></svg>')

# ---- Step counter and the note about the waits
steps = Q['steps']; steps[0] = T('open', 15.8); N = len(steps); hud0 = T('open') - .3
roll = ''.join(f"tl.to('#roll',{{y:{-(i + 1) * 40},duration:.24,ease:'power3.out',overwrite:'auto'}},{t});" for i, t in enumerate(steps))
comp('hud', f""".tag{{opacity:0;position:absolute;top:54px;height:64px;border-radius:32px;display:flex;align-items:center;padding:0 30px;font-size:29px;font-weight:560;letter-spacing:-.012em;{CHIP}}}
#note{{left:96px}} #count{{right:96px;gap:12px}} #win{{height:40px;overflow:hidden;min-width:38px;text-align:right;font-variant-numeric:tabular-nums;font-weight:680;color:#bfeaff}} #roll div{{height:40px;line-height:40px}}""",
     f'''        <div class="tag" id="note">Real screen recording, waits shortened</div>
        <div class="tag" id="count" data-layout-allow-overflow><span>Step</span><div id="win" data-layout-allow-overflow><div id="roll">{''.join(f'<div>{i}</div>' for i in range(N + 1))}</div></div></div>''',
     f"tl.set('.tag',{{opacity:0,y:-26}},0);tl.to('#note',{{opacity:1,y:0,duration:.6,ease:'power3.out'}},{r(hud0)});tl.to('#note',{{opacity:0,y:-26,duration:.45,ease:'power3.in'}},{r(T('ask2') + .4)});tl.to('#count',{{opacity:1,y:0,duration:.6,ease:'power3.out'}},{r(steps[0] - .25)});tl.to('#count',{{opacity:0,y:-26,duration:.45,ease:'power3.in'}},{r(OUT - .3)});" + roll)

# ---- Words of the opening and the ending
def words(s): return ' '.join(f'<b>{w}</b>' for w in s.split(' '))
comp('titles', """.t{position:absolute;left:0;right:0;text-align:center;letter-spacing:-.045em;font-weight:620;font-size:124px;line-height:1.04}
.t b{display:inline-block;font-weight:inherit;opacity:0} #t1,#t2{top:690px} #t3{top:762px;font-size:84px} #t4{opacity:0;top:884px;font-size:36px;font-weight:480;letter-spacing:-.016em;color:rgba(224,240,252,.82)}""",
     f'''        <div class="t" id="t1">{words('This is Friday.')}</div>
        <div class="t" id="t2">{words('You talk. She works your Mac.')}</div>
        <div class="t" id="t3">{words('Just say the name.')}</div>
        <div class="t" id="t4">2 flights, 1 hotel, 3 calendar events and a plan for every day, from one conversation.</div>''',
     f"""const inn=(s,t,g=.07)=>tl.fromTo(s,{{opacity:0,y:64,filter:'blur(12px)'}},{{opacity:1,y:0,filter:'blur(0px)',duration:.8,ease:'power4.out',stagger:g}},t),out=(s,t)=>tl.to(s,{{opacity:0,y:-54,filter:'blur(10px)',duration:.36,ease:'power3.in',stagger:.03}},t);
tl.set('.t b,#t4',{{opacity:0}},0);inn('#t1 b',.6);out('#t1 b',1.95);inn('#t2 b',2.15,.055);out('#t2 b',3.85);inn('#t3 b',{r(OUT + 2.75)});inn('#t4',{r(OUT + 3.5)});tl.to('#t3 b,#t4',{{opacity:0,duration:.6,ease:'none'}},{r(D - .68)});""")

# ---- Sound
def sfx(i, f, t, v, d): return f'      <audio id="fx{i:02d}" src="assets/sfx/{f}.mp3" data-start="{r(t)}" data-duration="{d}" data-volume="{r(v * 1.25)}" data-track-index="{20 + i % 4}"></audio>'
FX = [('impact-bass-1', .3, .34, 2.1), ('whoosh-cinematic', 3.7, .30, 3.2), ('whoosh', T('list') + .35, .16, .57), ('whoosh', T('back') + .7, .14, .57), ('whoosh', T('pull') + .1, .14, .57), ('whoosh', T('near', 348.4) + .3, .14, .57),
      ('whoosh', T('cal') + 1.1, .14, .57), ('whoosh', T('week') + .3, .16, .57), ('whoosh-cinematic', c0 + .5, .18, 3.0), ('whoosh', T('gath') - .5, .18, .57), ('whoosh', T('noteh') - .1, .15, .57),
      ('riser', OUT - 1.9, .16, 3.6), ('impact-bass-2', OUT + 2.3, .2, 2.5)]
FX += [('click-soft', T(n, s), .42, .36) for n, s in [('pick', 56.0), ('sel', 88.9), ('filt', 137.3), ('filt', 140.4), ('filt', 149.4), ('merc', 560.9), ('cal', 637.4), ('look', 661.6), ('ev1', 684.6), ('ev2', 705.4), ('gath', 870.6), ('gath', 876.9), ('note', 884.0)]]
FX += [('typing', T('cal') + .05, .22, .9), ('typing', T('type') + .5, .22, 1.2), ('typing', T('noteh', 893.75), .26, 1.4)]
FX.sort(key=lambda f: f[1]); fx = '\n'.join(sfx(i, *f) for i, f in enumerate(FX))
json.dump({'D': D, 'OUT': OUT}, open('film.json', 'w'))

def card(k): return f'<div class="card" id="k-{k}"><div class="rim"></div><img src="assets/img/{k}.png" alt="" /></div>'
FILM = json.dumps({'outro': r(OUT), 'end': D, 'letters': json.load(open('assets/lib/friday-letters.json'))}, separators=(',', ':'))
open('index.html', 'w').write(f'''<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=1920, height=1080" />
    <title>Friday plans a trip to Paris</title>
    <script src="assets/lib/gsap.min.js"></script>
    <style>
      * {{ margin: 0; padding: 0; box-sizing: border-box; }}
      html, body {{ width: 1920px; height: 1080px; overflow: hidden; background: #04070c; }}
      #root {{ position: relative; width: 1920px; height: 1080px; overflow: hidden; background: #04070c; }}
      #gl {{ position: absolute; inset: 0; width: 1920px; height: 1080px; }}
      #stage {{ position: absolute; inset: 0; perspective: 2300px; perspective-origin: 50% 46%; }}
      #cam {{ opacity: 0; position: absolute; left: 204px; top: 75px; width: 1512px; height: 850px; transform-style: preserve-3d; }}
      .shade {{ position: absolute; inset: 40px 30px -30px; border-radius: 60px; background: rgba(0,0,0,.55); box-shadow: 0 60px 150px 70px rgba(0,0,0,.55); }}
      .edge {{ position: absolute; inset: -13px; border-radius: 33px; border: 2.5px solid rgba(176,222,255,.13); }}
      .rim {{ position: absolute; inset: -13px; border-radius: 33px; background: linear-gradient(135deg, rgba(255,255,255,.46), rgba(190,226,255,.14) 28%, rgba(255,255,255,.07) 55%, rgba(200,196,255,.18) 78%, rgba(255,255,255,.34)); box-shadow: inset 0 0 0 1px rgba(255,255,255,.34), inset 0 2px 1px rgba(255,255,255,.5), inset 0 0 24px rgba(180,225,255,.16); }}
      .screen {{ position: absolute; inset: 0; border-radius: 21px; overflow: hidden; background: #5b7c2c url('assets/img/first.jpg') center/cover; }}
      .screen video {{ position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }}
      #sheen {{ position: absolute; inset: -20% -40%; background: linear-gradient(112deg, transparent 42%, rgba(255,255,255,.055) 48%, rgba(255,255,255,.012) 52%, transparent 58%); }}
      #dim {{ position: absolute; inset: 0; background: #04070c; opacity: 0; }}
      .card {{ position: absolute; left: 625px; top: 305px; width: 670px; height: 414px; opacity: 0; }}
      .card img {{ position: absolute; inset: 0; width: 100%; height: 100%; border-radius: 18px; }}
      .card .rim {{ inset: -11px; border-radius: 28px; box-shadow: 0 50px 110px rgba(0,0,0,.55), inset 0 0 0 1px rgba(255,255,255,.34), inset 0 2px 1px rgba(255,255,255,.5); }}
    </style>
  </head>
  <body>
    <div id="root" data-composition-id="main" data-start="0" data-duration="{D}" data-width="1920" data-height="1080">
      <canvas id="gl" width="1920" height="1080"></canvas>
      <div id="stage" data-layout-allow-overflow>
        <div id="cam" data-layout-allow-overflow>
          <div class="shade" style="transform: translateZ(-90px)"></div>
          {''.join(f'<div class="edge" style="transform: translateZ({-3 * k}px)"></div>' for k in range(9, 0, -1))}
          <div class="rim"></div>
          <div class="screen" data-layout-allow-overflow style="transform: translateZ(1px)">
            <video id="screen" class="clip" src="assets/footage/screen.mp4" muted playsinline data-start="{INTRO}" data-duration="{r(OUT + 1.4 - INTRO)}" data-track-index="0"></video>
            <div id="sheen"></div>
            <div id="dim"></div>
          </div>
        </div>
        {card('flights')}{card('calendar')}{card('hotel')}
      </div>
      <div id="s-hud" data-composition-id="hud" data-composition-src="compositions/hud.html" data-start="0" data-duration="{D}" data-track-index="1" data-track-kind="graphics" style="position:absolute;inset:0;z-index:3"></div>
      <div id="s-captions" data-composition-id="captions" data-composition-src="compositions/captions.html" data-start="0" data-duration="{D}" data-track-index="2" data-track-kind="captions" style="position:absolute;inset:0;z-index:4"></div>
      <div id="s-titles" data-composition-id="titles" data-composition-src="compositions/titles.html" data-start="0" data-duration="{D}" data-track-index="3" data-track-kind="graphics" style="position:absolute;inset:0;z-index:5"></div>
      <audio id="a-you" src="assets/audio/you.wav" data-start="0" data-duration="{D}" data-volume="1" data-track-index="10"></audio>
      <audio id="a-friday" src="assets/audio/friday.wav" data-start="0" data-duration="{D}" data-volume="1" data-track-index="11"></audio>
      <audio id="a-music" src="assets/audio/music.wav" data-start="0" data-duration="{D}" data-volume="1" data-track-index="12"></audio>
{fx}
    </div>
    <script>window.FILM = {FILM};</script>
    <script>
      const tl = gsap.timeline({{ paused: true }});
      {chr(10).join('      ' + c for c in cam).strip()}
      {chr(10).join('      ' + c for c in cards).strip()}
      tl.fromTo('#sheen', {{ xPercent: -30 }}, {{ xPercent: 30, duration: {r(OUT - 4)}, ease: 'none' }}, 4);
      window.__timelines = window.__timelines || {{}};
      window.__timelines['main'] = tl;
    </script>
    <script type="module" src="assets/lib/glass.js"></script>
  </body>
</html>
''')
print(f'{D} s, {len(caps)} captions, {N} steps, {len(FX)} effects')
