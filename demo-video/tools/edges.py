"""Continues the wallpaper by 52 points on each side, so the 16:10 screen fills a 16:9 film with nothing cut off.

edges.py   reads one empty-desktop frame of recording/trip.mov, writes assets/img/edge-left.png and edge-right.png
The wallpaper is a magnified bitmap: its rows run along (104, 30) pixels and its columns along (-107, 183). Each strip
copies the recorded pattern along those directions. Only wallpaper is made here, never anything of an app."""
import os, subprocess, numpy as np
os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
W, H, N = 3024, 1964, 104
raw = subprocess.run(['ffmpeg', '-v', 'error', '-ss', '5', '-i', 'recording/trip.mov', '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True).stdout
a = np.frombuffer(raw, np.uint8).reshape(H, W, 3).astype(float)
def ground(cols):                                                   # the plain green of every row, without the pattern
    g = np.percentile(a[:, cols], 88, axis=1); k = np.ones(121) / 121
    return np.stack([np.convolve(np.pad(g[:, c], 60, 'edge'), k, 'valid') for c in range(3)], 1)
gl, gr = ground(slice(0, 500)), ground(slice(-500, None))
yy = np.arange(H)
def copy(xs, dy, g):                                                # the pixels at columns xs, dy rows away, with the brightness of the row they land in
    src = np.clip(yy + dy, 0, H - 1); return a[src][:, xs] * (g[yy] / g[src])[:, None]
plain = lambda g: np.repeat(g[:, None], N, 1)
right = copy(np.arange(W - N, W), -30, gr)
rim = lambda x: 1100 + .2885 * x                                    # the desktop's top line, where the letters end
for x in range(N): right[:int(rim(x)) - 6, x] = plain(gr)[:int(rim(x)) - 6, x]
left = copy(np.arange(0, N), 30, gl)
cols = copy(np.arange(3, N + 3), -183, gl)                         # along the columns: the slanted side of the window
for x in range(N):
    slope = lambda y0: int(y0 + .2885 * (x - N))                    # a row of the pattern that meets the recording at y0
    left[slope(440):int(836 + 1.66 * (N - x)), x] = plain(gl)[slope(440):int(836 + 1.66 * (N - x)), x]
    k = (N - 1 - x) // 26 + 1                                       # a letter the screen's edge cuts through: two more squares of it
    if k < 3: r = np.arange(slope(490), slope(610)); left[r, x] = a[np.clip(r + int(7.5 * k), 0, H - 1), x - N + 26 * k] * gl[r] / gl[r + int(7.5 * k)]
    side = int(850 + 1.66 * (N - x))                                # the slanted dark line, continued
    left[side - 14:slope(1478), x] = cols[side - 14:slope(1478), x]
for n, p in (('left', left), ('right', right)):
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{N}x{H}', '-i', '-', f'assets/img/edge-{n}.png'], input=np.clip(p, 0, 255).astype(np.uint8).tobytes(), check=True)
