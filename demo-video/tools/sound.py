"""Levels both voices and lays the music under them: quiet under speech, up in the opening and the ending."""
import json, os, subprocess, sys
os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
D = json.load(open('film.json'))['D']; A = 'assets/audio/'
def ff(*x):
    r = subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-y', *map(str, x)], capture_output=True, text=True)
    if r.returncode: sys.exit(r.stderr[-1200:])
    return r.stderr
def lufs(f, flt='anull'): return float(ff('-i', f, '-af', flt + ',ebur128', '-f', 'null', '-').rsplit('I:', 1)[1].split('LUFS')[0])
for f, target in (('you', -15), ('friday', -15)):                # same loudness for both speakers, peaks held at -2 dB
    eq = 'highpass=f=75,' + ('' if f == 'you' else 'equalizer=f=3200:t=q:w=1:g=1.5,') + 'acompressor=threshold=-22dB:ratio=2.4:attack=8:release=160'
    raw = A + f + '.wav'; g = target - lufs(raw, eq); tmp = A + f + '-l.wav'
    ff('-i', raw, '-af', f'{eq},volume={g:.2f}dB,alimiter=limit=0.79:level=false', '-ar', 48000, '-ac', 2, tmp); os.replace(tmp, raw)
# Music: 0-48, then 16-48 as often as needed, then the track's own ending from 48 on; all on the beat (120 BPM).
tail = 9.2; body = D - tail; loops = 0
while 48 + 32 * loops < body: loops += 1
cut = 48 + 32 * loops - body                                      # what is left over comes off a loop, in whole bars; the rest off the start
bars = int(cut // 2) * 2; rest = cut - bars
parts = [(rest, 48)] + [(16, 48)] * loops; parts[-1] = (16 + bars, 48) if bars < 32 else parts[-1]; parts.append((48, 61))
g = ''.join(f'[0:a]atrim={a:.4f}:{b:.4f},asetpts=PTS-STARTPTS,afade=t=in:d=0.004[p{i}];' for i, (a, b) in enumerate(parts))
g += ''.join(f'[p{i}]' for i in range(len(parts))) + f'concat=n={len(parts)}:v=0:a=1,aresample=48000,volume=0.50,afade=t=in:d=0.6[m];'
g += '[1:a][2:a]amix=2:normalize=0,volume=1.75,apad[k];[m][k]sidechaincompress=threshold=0.02:ratio=5:attack=60:release=650:makeup=1[d];[d]apad,atrim=0:' + f'{D},afade=t=out:st={D - .5}:d=0.5[o]'
ff('-i', 'recording/track.mp3', '-i', A + 'you.wav', '-i', A + 'friday.wav', '-filter_complex', g, '-map', '[o]', '-ar', 48000, A + 'music.wav')
print('you', lufs(A + 'you.wav'), 'friday', lufs(A + 'friday.wav'), 'music', lufs(A + 'music.wav'), 'parts', parts)
