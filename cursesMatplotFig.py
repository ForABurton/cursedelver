#!/usr/bin/env python3
import curses
import numpy as np
from matplotlib import pyplot as plt

CHARS = " .:-=+*#%@"

# ------------------------------------------------------------
# Camera
# ------------------------------------------------------------
class Camera:
    def __init__(self):
        self.ox = 0.0
        self.oy = 0.0
        self.zoom = 1.0
        self.mode = "raster"   # <- track current mode

    def pan(self, dx, dy):
        self.ox += dx / self.zoom
        self.oy += dy / self.zoom

    def zoom_at(self, factor, cx, cy):
        """Zoom behavior differs by mode."""
        old_zoom = self.zoom
        new_zoom = old_zoom * factor
        if new_zoom < 0.05:
            return

        if getattr(self, "mode", "raster") == "raster":
            # Pixel-anchored zoom for image mode
            ix = self.ox + cx / old_zoom
            iy = self.oy + cy / old_zoom
            self.zoom = new_zoom
            self.ox = ix - cx / new_zoom
            self.oy = iy - cy / new_zoom
        else:
            # Vector/data mode: pure scale, no translation
            self.zoom = new_zoom
            #self.ox = 0
            #self.oy = 0


# ------------------------------------------------------------
# ------------------------------------------------------------

def dither_floyd_steinberg(arr):
    arr = arr.copy()
    h, w = arr.shape
    for y in range(h-1):
        for x in range(1, w-1):
            old = arr[y, x]
            new = round(old * (len(CHARS)-1)) / (len(CHARS)-1)
            arr[y, x] = new
            diff = old - new
            arr[y, x+1] += diff * 7/16
            arr[y+1, x-1] += diff * 3/16
            arr[y+1, x]   += diff * 5/16
            arr[y+1, x+1] += diff * 1/16
    return np.clip(arr, 0, 1)


def render_fig_to_gray(fig):
    fig.canvas.draw()
    buf = np.asarray(fig.canvas.buffer_rgba(), dtype=np.float32)
    gray = (0.299 * buf[:,:,0] +
            0.587 * buf[:,:,1] +
            0.114 * buf[:,:,2])
    return gray


def slice_and_resize(gray, cam, h, w):
    H, W = gray.shape
    uh = h / cam.zoom
    uw = w / cam.zoom

    oy = min(max(cam.oy, 0), H - uh)
    ox = min(max(cam.ox, 0), W - uw)

    iy0 = int(oy)
    ix0 = int(ox)
    iy1 = min(int(iy0 + uh), H)
    ix1 = min(int(ix0 + uw), W)

    region = gray[iy0:iy1, ix0:ix1]

    rh, rw = region.shape
    ys = np.linspace(0, rh-1, h).astype(int)
    xs = np.linspace(0, rw-1, w).astype(int)
    small = region[ys][:, xs]

    return small


def grayscale_to_ascii_and_color(small, palette_size, dither_enabled):
    arr = small.astype(np.float32)
    arr -= arr.min()
    arr /= (arr.max() + 1e-9)

    if dither_enabled:
        arr = dither_floyd_steinberg(arr)

    idx = (arr * (len(CHARS)-1)).astype(int)
    chars = np.take(list(CHARS), idx)

    if palette_size <= 1:
        return chars, None

    color_idx = (arr * (palette_size - 1)).astype(int)
    return chars, color_idx


# ------------------------------------------------------------
# Vector mode
# ------------------------------------------------------------

def bresenham(x0, y0, x1, y1):
    points = []
    dx = abs(x1-x0)
    dy = -abs(y1-y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    err = dx + dy
    while True:
        points.append((x0,y0))
        if x0 == x1 and y0 == y1:
            break
        e2 = 2*err
        if e2 >= dy:
            err += dy
            x0 += sx
        if e2 <= dx:
            err += dx
            y0 += sy
    return points


def draw_vector_plot(stdscr, fig, cam, h, w):
    ax = fig.axes[0]

    # Compute global bounds across all lines (once per frame)
    xmins, xmaxs, ymins, ymaxs = [], [], [], []
    for line in ax.lines:
        data = line.get_xydata()
        xmins.append(data[:, 0].min())
        xmaxs.append(data[:, 0].max())
        ymins.append(data[:, 1].min())
        ymaxs.append(data[:, 1].max())

    xmin, xmax = min(xmins), max(xmaxs)
    ymin, ymax = min(ymins), max(ymaxs)

    # Global center and extent
    cx = (xmin + xmax) / 2 + cam.ox
    cy = (ymin + ymax) / 2 + cam.oy * -1
    dx = (xmax - xmin) / cam.zoom
    dy = (ymax - ymin) / cam.zoom

    left   = cx - dx/2
    right  = cx + dx/2
    bottom = cy - dy/2
    top    = cy + dy/2

    def to_scr(x, y):
        sx = int((x - left) / (right - left) * (w-1))
        sy = int((1 - (y - bottom) / (top - bottom)) * (h-1))
        return sx, sy

    # Draw bounding box
    for px in range(w):
        stdscr.addch(0, px, '-')
        stdscr.addch(h-1, px, '-')
    for py in range(h):
        stdscr.addch(py, 0, '|')
        stdscr.addch(py, w-1, '|')

    # Draw X and Y axes (if within visible range)
    # x-axis (y=0)
    if bottom <= 0 <= top:
        _, sy0 = to_scr(0, 0)
        for px in range(1, w-1):
            stdscr.addch(sy0, px, '-')

    # y-axis (x=0)
    if left <= 0 <= right:
        sx0, _ = to_scr(0, 0)
        for py in range(1, h-1):
            stdscr.addch(py, sx0, '|')

    # Small origin marker
    if left <= 0 <= right and bottom <= 0 <= top:
        sx0, sy0 = to_scr(0, 0)
        if 0 <= sx0 < w and 0 <= sy0 < h:
            stdscr.addch(sy0, sx0, '+')

    # Draw all data lines in shared coordinate space
    for line in ax.lines:
        data = line.get_xydata()
        for (x0, y0), (x1, y1) in zip(data[:-1], data[1:]):
            sx0, sy0 = to_scr(x0, y0)
            sx1, sy1 = to_scr(x1, y1)
            for px, py in bresenham(sx0, sy0, sx1, sy1):
                if 0 <= px < w and 0 <= py < h:
                    stdscr.addch(py, px, '*')




# ------------------------------------------------------------
# UI
# ------------------------------------------------------------

def show_figure_curses(stdscr, fig):
    curses.curs_set(0)

    def safe_init_colors():
        curses.start_color()
        if curses.COLORS < 8:
            return 0
        basic = [
            curses.COLOR_WHITE,
            curses.COLOR_BLUE,
            curses.COLOR_CYAN,
            curses.COLOR_GREEN,
            curses.COLOR_YELLOW,
            curses.COLOR_MAGENTA,
            curses.COLOR_RED,
            curses.COLOR_BLACK,
        ]
        max_pairs = min(len(basic), curses.COLOR_PAIRS - 1)
        for i in range(max_pairs):
            try:
                curses.init_pair(i+1, basic[i], -1)
            except:
                return i
        return max_pairs

    palette_size = safe_init_colors()
    gray = render_fig_to_gray(fig)
    cam = Camera()
    mode = "raster"
    dither_enabled = False

    PAN_STEP = 1
    ZOOM_STEP = 1.05
    # base step values; will be adjusted per mode each frame
    BASE_PAN_RASTER = 4
    BASE_ZOOM_RASTER = 1.05
    BASE_PAN_VECTOR = 0.1
    BASE_ZOOM_VECTOR = 1.08


    def autofit(cam, fig, h, w, gray, mode):
        if mode == "raster":
            H, W = gray.shape
            cam.zoom = max(W / w, H / h)
            cam.ox = (W - w * cam.zoom) / 2
            cam.oy = (H - h * cam.zoom) / 2
            return

        if mode == "vector":
            # Neutral centered view around (0,0) with a modest zoom-in
            cam.zoom = 1.08
            cam.ox = 0.0
            cam.oy = 0.0
            return



    while True:
        stdscr.clear()
        h, w = stdscr.getmaxyx()
        h -= 1

        # adjust step sizes dynamically for current mode
        if mode == "raster":
            PAN_STEP = BASE_PAN_RASTER
            ZOOM_STEP = BASE_ZOOM_RASTER
        else:
            PAN_STEP = BASE_PAN_VECTOR
            ZOOM_STEP = BASE_ZOOM_VECTOR


        if mode == "raster":
            small = slice_and_resize(gray, cam, h, w)
            chars, color_idx = grayscale_to_ascii_and_color(small, palette_size, dither_enabled)

            for y in range(h):
                row = chars[y]
                if color_idx is None:
                    stdscr.addstr(y, 0, "".join(row))
                else:
                    for x in range(w):
                        stdscr.addstr(y, x, row[x], curses.color_pair(color_idx[y, x] + 1))
        else:
            draw_vector_plot(stdscr, fig, cam, h, w)

        status = (
            f"[{mode}] d=dither:{dither_enabled}  arrows=pan  +/-=zoom  v=switch a=autofit q=quit "
            f"zoom={cam.zoom:.2f} ox={cam.ox:.2f} oy={cam.oy:.2f}"
        )
        stdscr.addstr(h, 0, status[:w-1])

        stdscr.refresh()

        key = stdscr.getch()
        if key == ord('q'):
            break
        elif key == ord('v'):
            mode = "vector" if mode == "raster" else "raster"
            cam.mode = mode
        elif key == ord('d'):
            dither_enabled = not dither_enabled

        elif key == curses.KEY_UP:
            cam.pan(0, -PAN_STEP)
        elif key == curses.KEY_DOWN:
            cam.pan(0, PAN_STEP)
        elif key == curses.KEY_LEFT:
            cam.pan(-PAN_STEP, 0)
        elif key == curses.KEY_RIGHT:
            cam.pan(PAN_STEP, 0)
        elif key == ord('a'):
            autofit(cam, fig, h, w, gray, mode)
        elif key == ord('+'):
            cam.zoom_at(ZOOM_STEP, w//2, h//2)
        elif key == ord('-'):
            cam.zoom_at(1/ZOOM_STEP, w//2, h//2)


# ------------------------------------------------------------
# Example
# ------------------------------------------------------------
def delver_matplotlib_viewer(obj, ctx=None):
    import curses
    fig = obj
    def launch(stdscr):
        show_figure_curses(stdscr, fig)
    curses.wrapper(launch)
    return ctx


if __name__ == "__main__":
    x = np.linspace(0, 10, 300)
    y = np.sin(x) * np.cos(x*2)

    fig = plt.figure(figsize=(6,3))
    plt.plot(x,y)
    plt.title("Interactive ASCII/Vector Matplotlib (with dithering)")
    plt.tight_layout()

    curses.wrapper(show_figure_curses, fig)

