#!/usr/bin/env python3
#cursesScope.py
import curses
import numpy as np
import os
import wave
import math
import sys

try:
    import soundfile as sf
    HAVE_SNDFILE = True
except:
    HAVE_SNDFILE = False


# ------------------------------------------------------------
# Input Normalization
# ------------------------------------------------------------

def load_signal(x, sample_rate=None):
    """
    Accepts:
        - ndarray (1D or 2D)
        - list / iterable
        - tuple: (data, sample_rate)
        - path string: wave / flac / aiff
    Returns:
        data: np.ndarray, shape=(channels, time)
        sr:   sample rate
    """
    if isinstance(x, tuple) and len(x) == 2:
        data, sr = x
        data = np.asarray(data)
        if data.ndim == 1:
            data = data.reshape(1,-1)
        elif data.ndim != 2:
            raise ValueError("Time-series must be 1D or 2D.")
        return data.astype(np.float32), sr

    if isinstance(x, np.ndarray):
        data = x
        if data.ndim == 1:
            data = data.reshape(1,-1)
        elif data.ndim != 2:
            raise ValueError("Time-series must be 1D or 2D.")
        return data.astype(np.float32), sample_rate

    if isinstance(x, (list, tuple)):
        arr = np.asarray(x, dtype=np.float32)
        if arr.ndim == 1:
            arr = arr.reshape(1,-1)
        elif arr.ndim != 2:
            raise ValueError("List time-series must be 1D or 2D.")
        return arr, sample_rate

    if isinstance(x, str) and os.path.exists(x):
        ext = x.lower().split('.')[-1]

        if HAVE_SNDFILE:
            try:
                data, sr = sf.read(x, always_2d=True)
                return data.T.astype(np.float32), sr
            except:
                pass

        if ext == "wav":
            with wave.open(x, "rb") as w:
                sr = w.getframerate()
                ch = w.getnchannels()
                n = w.getnframes()
                raw = w.readframes(n)
                data = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
                data = data.reshape(n, ch).T
                data /= 32768.0
                return data, sr

        raise ValueError(f"Cannot load {x}: install 'soundfile' for FLAC/AIFF/etc.")

    raise TypeError("Unsupported input type for load_signal().")


# ------------------------------------------------------------
# Interaction State
# ------------------------------------------------------------

class ScopeState:
    def __init__(self, data, sr):
        self.data = data
        self.sr = sr
        self.channels = data.shape[0]
        self.length = data.shape[1]

        self.cur_ch = 0
        self.t0 = 0
        self.win = min(2000, self.length)

        self.amp = 1.0
        self.show_envelope = False
        self.show_spectrogram = False
        self.fixed_baseline = True

    @property
    def t1(self):
        return self.t0 + self.win

    def clamp_view(self):
        if self.t0 < 0:
            self.t0 = 0
        if self.t1 > self.length:
            self.t0 = max(0, self.length - self.win)

    def scroll(self, delta):
        self.t0 += int(delta)
        self.clamp_view()

    def zoom_time(self, factor, anchor=0.5):
        old = self.win
        new = int(old / factor)
        new = max(32, min(new, self.length))
        anchor_sample = self.t0 + int(anchor * old)
        self.t0 = anchor_sample - int(anchor * new)
        self.win = new
        self.clamp_view()

    def change_channel(self, d):
        self.cur_ch = (self.cur_ch + d) % self.channels


# ------------------------------------------------------------
# Rendering (waveform / envelope / spectrogram)
# ------------------------------------------------------------

ASCII_WAVE = " .:-=+*#%@"
ASCII_SPEC = " ▁▂▃▄▅▆▇█"

def draw_waveform(stdscr, state):
    h, w = stdscr.getmaxyx()
    h -= 1
    sig = state.data[state.cur_ch, state.t0:state.t1]
    mid = 0 if state.fixed_baseline else np.median(sig)
    amp = state.amp if state.fixed_baseline else state.amp/(np.std(sig)+1e-9)
    sig = (sig - mid)*amp
    block = max(1, len(sig)//w)
    xs = sig[:block*w].reshape(w,block)
    mn = xs.min(axis=1)
    mx = xs.max(axis=1)
    for x in range(w):
        a = int((1-(mx[x]+1)/2)*(h-1))
        b = int((1-(mn[x]+1)/2)*(h-1))
        if b < a: a,b=b,a
        for y in range(a,b+1):
            stdscr.addch(y,x,"█")

def draw_envelope(stdscr, state):
    h, w = stdscr.getmaxyx()
    h-=1
    sig = state.data[state.cur_ch, state.t0:state.t1]
    mid = 0 if state.fixed_baseline else np.median(sig)
    amp = state.amp if state.fixed_baseline else state.amp/(np.std(sig)+1e-9)
    sig = (sig-mid)*amp
    block = max(1,len(sig)//w)
    xs = sig[:block*w].reshape(w,block)
    mn = xs.min(axis=1)
    mx = xs.max(axis=1)
    for x in range(w):
        hi = int((1-(mx[x]+1)/2)*(h-1))
        lo = int((1-(mn[x]+1)/2)*(h-1))
        if lo < hi: hi,lo=lo,hi
        for y in range(hi,lo+1):
            stdscr.addch(y,x,"│")

def draw_spectrogram(stdscr, state):
    import numpy as np
    from numpy.fft import rfft
    h,w = stdscr.getmaxyx()
    h-=1
    sig = state.data[state.cur_ch, state.t0:state.t1]
    N = min(max(int(state.win*0.03)+64,32),len(sig))
    step = max(1,N//2)
    cols=[]
    for st in range(0,len(sig)-N,step):
        f=np.abs(rfft(sig[st:st+N]))
        f=np.log(f+1e-6)
        cols.append(f)
    if not cols: return
    S=np.stack(cols,axis=1)
    S-=S.min(); S/=S.max()+1e-9
    S=(S+np.roll(S,1,1)+np.roll(S,-1,1))/3
    F,T=S.shape
    ys=np.linspace(0,F-1,h).astype(int)
    xs=np.linspace(0,T-1,w).astype(int)
    S=S[ys][:,xs]
    for y in range(h):
        for x in range(w):
            stdscr.addch(y,x,ASCII_SPEC[int(S[y,x]*(len(ASCII_SPEC)-1))])


# ------------------------------------------------------------
# Main Curses Loop
# ------------------------------------------------------------
def cursesScope(stdscr, x, sample_rate=None):
    data, sr = load_signal(x, sample_rate)
    state = ScopeState(data, sr)

    curses.curs_set(0)
    stdscr.nodelay(True)

    last_draw_state = None  # remember last drawn view

    while True:
        key = stdscr.getch()
        changed = False

        # ------------------------------------------------------------
        # Input handling
        # ------------------------------------------------------------
        if key == ord('q'):
            break

        elif key == curses.KEY_LEFT:
            state.scroll(-state.win * 0.05); changed = True
        elif key == curses.KEY_RIGHT:
            state.scroll(+state.win * 0.05); changed = True

        elif key in (ord('+'), ord('=')):
            state.zoom_time(1.2); changed = True
        elif key == ord('-'):
            state.zoom_time(1/1.2); changed = True

        elif key == curses.KEY_UP:
            state.amp *= 1.1; changed = True
        elif key == curses.KEY_DOWN:
            state.amp /= 1.1; changed = True

        elif key == ord('e'):
            state.show_envelope = not state.show_envelope
            state.show_spectrogram = False
            changed = True

        elif key == ord('s'):
            state.show_spectrogram = not state.show_spectrogram
            state.show_envelope = False
            changed = True

        elif key == ord('c'):
            state.change_channel(+1); changed = True

        # ------------------------------------------------------------
        # Draw only if something changed or first draw
        # ------------------------------------------------------------
        draw_state = (state.cur_ch, state.t0, state.win, state.amp,
                      state.show_envelope, state.show_spectrogram)

        if changed or draw_state != last_draw_state:
            stdscr.clear()

            if state.show_spectrogram:
                draw_spectrogram(stdscr, state)
            elif state.show_envelope:
                draw_envelope(stdscr, state)
            else:
                draw_waveform(stdscr, state)

            h, w = stdscr.getmaxyx()
            status = (
                f"ch {state.cur_ch+1}/{state.channels}  "
                f"t [{state.t0/state.sr:.3f}s – {state.t1/state.sr:.3f}s]  "
                f"amp {state.amp:.2f}  "
                f"mode={'spec' if state.show_spectrogram else ('env' if state.show_envelope else 'wave')}  "
                "←→ scroll  +/- zoom  ↑↓ amp  e env  s spec  c chan  q quit"
            )
            stdscr.addstr(h-1, 0, status[:w-1])
            stdscr.refresh()

            last_draw_state = draw_state

        # If nothing happened, idle lightly (prevents CPU spin)
        if key == -1:
            curses.napms(10)



# ------------------------------------------------------------
# Entry Point
# ------------------------------------------------------------
def delver_timeseries_viewer(obj, ctx=None):
    """
    Delver-compatible entry point for waveform / spectrogram inspection.
    """
    import curses
    curses.wrapper(lambda scr: cursesScope(scr, obj))
    return ctx


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage:")
        print("  python3 cursesScope.py <signal_or_wav_file>")
        sys.exit(1)

    x = sys.argv[1]
    curses.wrapper(cursesScope, x)

