"""The cut. Turns the one real recording into the footage, voice tracks and cue times of the film.

edit.py [--audio]   reads recording/trip.mov, recording/friday.wav, recording/lines/, writes assets/ and cues.json
Every segment is (name, from, to, speed) in seconds of the recording: the order and the pictures are the real ones,
only the waits are shortened. Private things (profile, other calendar events, the owner's name) are filled in."""
import json, os, subprocess, sys
os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
R = 'recording/'; INTRO = 3.4; Q = 1.07
SEG = [
 ('ask1', 4.344, 12.9, Q), ('open', 15.3, 18.9, 1), ('list', 25.0, 29.0, 1),
 ('ask2', 44.3, 51.0, Q), ('pick', 54.7, 57.6, 1.2), ('back', 61.5, 67.2, 1),
 ('ask3', 80.2, 83.0, Q), ('sel', 88.7, 90.6, 1), ('selh', 113.0, 114.0, 1),
 ('ask4', 120.3, 125.1, Q), ('tabs', 127.8, 131.8, 2.6), ('filt', 136.2, 150.4, 3.4), ('pull', 150.4, 156.6, 1),
 ('ask5', 318.4, 326.8, Q), ('type', 332.0, 341.0, 4.2), ('near', 341.0, 352.0, 2.4), ('nearh', 352.0, 357.2, 1),
 ('ask6', 547.0, 551.3, Q), ('merc', 557.2, 565.6, 2.3), ('merch', 588.0, 589.2, 1),
 ('ask7', 594.6, 600.2, Q), ('cal', 629.9, 637.85, 2.2), ('calh', 638.2, 642.4, 1),
 ('ask8', 651.9, 657.3, Q), ('look', 661.45, 663.2, 1.2), ('ev1', 677.95, 685.2, 3.2), ('ev1s', 685.5, 687.2, 1.7), ('ev2', 702.3, 705.75, 2), ('ev2s', 706.05, 707.4, 1.35), ('week', 726.9, 731.2, 1),
 ('ask9', 853.7, 864.5, Q), ('gath', 870.2, 878.8, 3.6), ('note', 879.6, 888.0, 2.4), ('noteh', 893.6, 897.4, 1), ('scroll', 919.8, 924.2, 1.1),
 ('ask10', 949.5, 953.0, Q), ('bye', 955.6, 959.6, 1),
]
start, t = {}, INTRO
for n, a, b, s in SEG: start[n] = t; t += (b - a) / s
END = t
SEG.append(('tail', 959.6, 961.7, 1)); start['tail'] = END          # under the fade to the empty desktop
seg = {n: (a, b, s) for n, a, b, s in SEG}
def at(n, src): a, b, s = seg[n]; return start[n] + (src - a) / s

# The user's lines: the clean file of what was played into the room, at the moment it was played.
YOU = [('ask1', 1, 5.80), ('ask2', 2, 44.54), ('ask3', 3, 80.43), ('ask4', 4, 120.56), ('ask5', 7, 318.67),
       ('ask6', 10, 547.25), ('ask7', 11, 594.83), ('ask8', 12, 652.10), ('ask9', 14, 853.97), ('ask10', 16, 949.76)]
CUT = {12: 4.62}   # line 12 without its second sentence
# Friday's own voice from the recording: (starts in the film, from, to)
FRI = [(at('list', 25.05), 25.05, 28.80), (at('back', 61.7), 70.12, 73.60), (at('back', 61.7) + 3.55, 77.56, 78.72),
       (at('pull', 150.6), 155.44, 158.72), (at('pull', 150.6) + 3.38, 163.60, 166.50),
       (at('near', 345.0), 353.93, 363.34), (at('calh', 638.5), 643.48, 646.78), (at('week', 727.3), 744.58, 747.50),
       (at('noteh', 894.5), 901.55, 907.68), (at('bye', 956.05), 956.05, 959.3)]

def run(*x):
    r = subprocess.run([str(i) for i in x], capture_output=True, text=True)
    if r.returncode: sys.exit(r.stderr[-1500:])
def track(items, out):
    args, f = [], []
    for i, (when, src, a, b, extra) in enumerate(items):
        args += ['-ss', f'{a:.3f}', '-t', f'{b - a:.3f}', '-i', src]; d = (b - a) / (Q if extra else 1)
        f.append(f"[{i}:a]aresample=48000,aformat=channel_layouts=mono,{extra}afade=t=in:d=0.02,afade=t=out:st={d - .06:.3f}:d=0.06,adelay={round(when * 1000)}[a{i}]")
    n = len(items)
    f.append(''.join(f'[a{i}]' for i in range(n)) + f'amix=inputs={n}:normalize=0:dropout_transition=0,apad=whole_dur={END + 8:.2f}[o]')
    run('ffmpeg', '-v', 'error', '-y', *args, '-filter_complex', ';'.join(f), '-map', '[o]', '-t', f'{END + 8:.2f}', '-c:a', 'pcm_s16le', out)
def dur(p): return float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', p], capture_output=True, text=True).stdout)
you = []
for n, line, src in YOU:
    p = f'{R}lines/line-{line:02d}.wav'; you.append((at(n, src), p, 0, CUT.get(line, dur(p)), f'atempo={Q},'))
track(you, 'assets/audio/you.wav')
track([(w, R + 'friday.wav', a, b, '') for w, a, b in FRI], 'assets/audio/friday.wav')
# Every step Friday took in the parts that are shown, from her own log, at the moment she took it.
TALK = json.load(open(R + 'lines.json')); LOG = [json.loads(x) for x in open(R + 'run.jsonl')]
TASKS = [d['t'] for d in LOG if d['type'] == 'task_start']
def shift():                                                    # the log's clock against the recording's: the shift that fits most lines
    best = max((sum(min(abs(q - o - r['began_t']) for q in TASKS) < .6 for r in TALK.values() if r.get('began_t')), -abs(o), o)
               for t0 in TASKS for r0 in TALK.values() if r0.get('began_t') for o in [t0 - r0['began_t']])
    return best[2], best[0]
OFF, fits = shift(); steps = []
for d in LOG:
    if d['type'] != 'timing' or not d.get('dispatched_t'): continue
    c = d['command'].strip(); x = d['dispatched_t'] - OFF
    if c.split(' ')[0] in ('wait', 'note', 'done', 'say', 'look'): continue
    for n, a, b, sp in SEG:
        if a <= x < b: steps.append((round(at(n, x), 3), c[:60])); break
steps.sort(); print(f'log clock fits {fits} lines; {len(steps)} steps shown'); [print('  ', *q) for q in steps]
json.dump({'steps': [q[0] for q in steps], 'intro': INTRO, 'end': END, 'start': start, 'seg': seg, 'you': [(round(w, 3), round((b - a) / Q, 3)) for w, _, a, b, _ in you],
           'fri': [(round(w, 3), round(b - a, 3)) for w, a, b in FRI]}, open('cues.json', 'w'), indent=1)
print(f'film body ends at {END:.1f} s'); print({k: round(v, 2) for k, v in start.items()})
if '--audio' in sys.argv: sys.exit()

# What gets filled in from the pixels around it: x, y, w, h in points of the screen, and when (recording seconds).
P = [(1086, 105, 270, 36, 15.78, 999), (1337, 153, 50, 52, 15.78, 999),
     (264, 154, 76, 32, 881.03, 999),
     (203, 625, 138, 28, 629, 638), (203, 625, 138, 28, 677, 685.3), (203, 625, 138, 28, 702, 705.8)]
for a, b in [(638.1, 660), (685.4, 688), (706, 708)]:      # this week's calendar, with other events in it
    P += [(x, y, w, h, a, b) for x, y, w, h in [(352, 341, 153, 40), (828, 292, 154, 28), (986, 292, 154, 52), (986, 377, 154, 29), (986, 617, 154, 29)]]
P += [(x, y, w, h, 726, 734) for x, y, w, h in [(352, 340, 153, 16), (511, 292, 153, 28), (986, 319, 154, 25), (1145, 319, 154, 25), (986, 352, 154, 28)]]
P += [(x, y, w, h, 736, 868) for x, y, w, h in [(352, 316, 153, 113), (669, 292, 153, 28), (986, 352, 154, 28), (986, 592, 154, 28)]]
for n in ('left', 'right'):                                 # the two strips of wallpaper from edges.py, in the recording's own colours
    run('ffmpeg', '-v', 'error', '-y', '-loop', '1', '-i', f'assets/img/edge-{n}.png', '-t', '60', '-r', '30', '-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p', '-colorspace', 'bt709', '-c:v', 'libx264', '-crf', '4', f'recording/edge-{n}.mp4')
jobs = []
for i, (n, a, b, s) in enumerate(SEG):
    v = []
    for x, y, w, h, t0, t1 in P:
        if t1 > a and t0 < b:
            on = '' if t0 <= a and t1 >= b else f":enable='between(t,{max(0, t0 - a):.2f},{t1 - a:.2f})'"
            v.append(f'delogo=x={x * 2}:y={y * 2}:w={w * 2}:h={h * 2}{on}')
    if n == 'week': v.append('drawbox=x=1981:y=1184:w=291:h=56:color=0x529ecf:t=fill')   # another event inside the flight's own block
    v += [f'setpts=(PTS-STARTPTS)/{s}', 'fps=30', 'format=yuv420p', 'pad=3232:1964:104:0[m];[m][1:v]overlay=0:0[l];[l][2:v]overlay=3128:0', 'crop=3232:1818:0:86', 'scale=2880:1620:flags=lanczos', 'format=yuv420p[o]']
    n_f = round((start[n] - INTRO + (b - a) / s) * 30) - round((start[n] - INTRO) * 30)
    jobs.append(['ffmpeg', '-v', 'error', '-y', '-hwaccel', 'videotoolbox', '-ss', f'{a:.3f}', '-t', f'{b - a + .3:.3f}', '-i', R + 'trip.mov', '-i', 'recording/edge-left.mp4', '-i', 'recording/edge-right.mp4',
                 '-filter_complex', '[0:v]' + ','.join(v), '-map', '[o]', '-frames:v', str(n_f), '-an', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '15', '-g', '15', f'assets/footage/s{i:02d}.mp4'])
for k in range(0, len(jobs), 5):
    ps = [subprocess.Popen(j, stderr=subprocess.PIPE, text=True) for j in jobs[k:k + 5]]
    for p in ps:
        e = p.communicate()[1]
        if p.returncode: sys.exit(e[-1500:])
open('assets/footage/list.txt', 'w').write(''.join(f"file 's{i:02d}.mp4'\n" for i in range(len(SEG))))
run('ffmpeg', '-v', 'error', '-y', '-f', 'concat', '-i', 'assets/footage/list.txt', '-c', 'copy', '-movflags', '+faststart', 'assets/footage/screen.mp4')
for i in range(len(SEG)): os.remove(f'assets/footage/s{i:02d}.mp4')
print('screen.mp4', dur('assets/footage/screen.mp4'), 'expected', round(END + 2.1 - INTRO, 2))
for n, x in (('desk', ''), ('desk-end', 'delogo=x=1172:y=388:w=32:h=44,')):      # the empty desktop: the opening, and the ending without the mouse
    run('ffmpeg', '-v', 'error', '-y', '-i', 'assets/footage/screen.mp4', '-frames:v', '1', '-vf', x + 'scale=in_color_matrix=bt709:out_color_matrix=bt601:out_range=pc,format=yuvj444p', '-q:v', '2', f'assets/img/{n}.jpg')
