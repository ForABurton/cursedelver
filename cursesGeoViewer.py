#!/usr/bin/env python3
import curses, sys, os, json, struct, math, time
import numpy as np

###############################################################################
# Utility functions
###############################################################################

ASCII_RAMPS = [
    " .:-=+*#%@",
    "@%#*+=-:. "
]

def clamp(v, lo, hi):
    return max(lo, min(hi, v))

def distance(a, b):
    return math.hypot(a[0]-b[0], a[1]-b[1])

def lerp(a, b, t):
    return a + (b - a) * t

def scale_to_ascii(arr, ramp, vmin=None, vmax=None):
    """Map float array to ASCII chars using given ramp."""
    if vmin is None: vmin = np.nanmin(arr)
    if vmax is None: vmax = np.nanmax(arr)
    if vmax == vmin: vmax = vmin + 1e-9
    norm = (arr - vmin) / (vmax - vmin)
    norm = np.clip(norm, 0, 1)
    idx = (norm * (len(ramp)-1)).astype(int)
    return np.vectorize(lambda i: ramp[i])(idx)
    
    
def get_bounds(layer):
    if layer.ltype == "geo":
        xs, ys = [], []
        for kind, pts, props in layer.data:
            xs.extend(pts[:, 0])
            ys.extend(pts[:, 1])
        return min(xs), min(ys), max(xs), max(ys)
    elif layer.ltype == "raster":
        h, w = layer.data.shape[:2]
        if layer.transform:
            ox, oy, sx, sy = layer.transform
            x0, y0 = ox, oy
            x1, y1 = ox + w * sx, oy + h * sy
            return min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)
        else:
            return 0, 0, w, h

def auto_fit_camera(cam, layers, w, h):
    all_bounds = [get_bounds(L) for L in layers if L.visible]
    xs = [b[0] for b in all_bounds] + [b[2] for b in all_bounds]
    ys = [b[1] for b in all_bounds] + [b[3] for b in all_bounds]
    xmin, ymin, xmax, ymax = min(xs), min(ys), max(xs), max(ys)

    cam.cx = (xmin + xmax) / 2
    cam.cy = (ymin + ymax) / 2
    scale_x = w / (xmax - xmin)
    scale_y = h / (ymax - ymin)
    cam.zoom = 0.8 * min(scale_x, scale_y)


###############################################################################
# GeoJSON Loader
###############################################################################

def load_geojson(path):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    feats = []
    if data.get("type") == "FeatureCollection":
        features = data["features"]
    elif data.get("type") == "Feature":
        features = [data]
    else:
        raise ValueError("Unsupported GeoJSON type")
    for feat in features:
        geom = feat.get("geometry")
        if not geom: continue
        gtype = geom["type"]
        coords = geom["coordinates"]
        feats.append((gtype, coords, feat.get("properties", {})))
    return feats

def flatten_geojson(features):
    """Return flat list of drawable lines/polygons/points"""
    out = []
    for gtype, coords, props in features:
        if gtype == "Point":
            out.append(("point", np.array(coords)[None, :], props))
        elif gtype == "LineString":
            out.append(("line", np.array(coords), props))
        elif gtype == "Polygon":
            for ring in coords:
                out.append(("line", np.array(ring), props))
        elif gtype == "MultiPolygon":
            for poly in coords:
                for ring in poly:
                    out.append(("line", np.array(ring), props))
        elif gtype == "MultiLineString":
            for line in coords:
                out.append(("line", np.array(line), props))
        elif gtype == "MultiPoint":
            out.append(("points", np.array(coords), props))
    return out

###############################################################################
# GeoTIFF Loader (uncompressed baseline)
###############################################################################

TIFF_TAGS = {
    256: "ImageWidth",
    257: "ImageLength",
    258: "BitsPerSample",
    259: "Compression",
    262: "PhotometricInterpretation",
    273: "StripOffsets",
    277: "SamplesPerPixel",
    278: "RowsPerStrip",
    279: "StripByteCounts",
    339: "SampleFormat",
    33550: "ModelPixelScaleTag",
    33922: "ModelTiepointTag",
}

TYPE_SIZES = {1:1, 2:1, 3:2, 4:4, 5:8, 12:8}

def read_ifd_entry(f, byte_order):
    tag = int.from_bytes(f.read(2), byte_order)
    ttype = int.from_bytes(f.read(2), byte_order)
    count = int.from_bytes(f.read(4), byte_order)
    val_off = int.from_bytes(f.read(4), byte_order)
    return tag, ttype, count, val_off

def parse_tiff(path):
    with open(path, "rb") as f:
        hdr = f.read(8)
        if hdr[:2] == b"II": byte_order = "little"
        elif hdr[:2] == b"MM": byte_order = "big"
        else: raise ValueError("Not a TIFF file")
        first_ifd = int.from_bytes(hdr[4:8], byte_order)
        f.seek(first_ifd)
        n_entries = int.from_bytes(f.read(2), byte_order)
        tags = {}
        for _ in range(n_entries):
            tag, ttype, count, val_off = read_ifd_entry(f, byte_order)
            here = f.tell()
            name = TIFF_TAGS.get(tag, str(tag))
            val_size = TYPE_SIZES.get(ttype, 1) * count
            if val_size <= 4:
                val = val_off
            else:
                f.seek(val_off)
                raw = f.read(val_size)
                if ttype in (3,4):
                    vals = [int.from_bytes(raw[i:i+TYPE_SIZES[ttype]], byte_order)
                            for i in range(0, len(raw), TYPE_SIZES[ttype])]
                elif ttype==5:
                    vals=[]
                    for i in range(0,len(raw),8):
                        num=int.from_bytes(raw[i:i+4],byte_order)
                        den=int.from_bytes(raw[i+4:i+8],byte_order)
                        vals.append(num/den)
                else:
                    vals = raw
                val = vals
            tags[name]=val
            f.seek(here)
        compression = tags.get("Compression",[1])
        if isinstance(compression,int): compression=[compression]
        if compression[0]!=1:
            raise ValueError("Compressed TIFF not supported (Compression≠1)")
        width = tags["ImageWidth"][0] if isinstance(tags["ImageWidth"],list) else tags["ImageWidth"]
        height= tags["ImageLength"][0] if isinstance(tags["ImageLength"],list) else tags["ImageLength"]
        bps = tags.get("BitsPerSample",[8])
        spp = tags.get("SamplesPerPixel",[1])[0]
        offsets = tags.get("StripOffsets")
        counts = tags.get("StripByteCounts")
        if not offsets: raise ValueError("Missing StripOffsets")
        dtype = np.uint8 if max(bps)<=8 else np.uint16
        arr = np.zeros((height, width, spp), dtype=dtype)
        for i, off in enumerate(offsets):
            f.seek(off)
            raw = f.read(counts[i])
            vals = np.frombuffer(raw, dtype=dtype)
            rows = int(len(vals)/(width*spp))
            vals = vals.reshape(rows, width, spp)
            y0 = i*rows
            arr[y0:y0+rows,:] = vals
        arr = arr.squeeze()
        scale = tags.get("ModelPixelScaleTag")
        tie = tags.get("ModelTiepointTag")
        transform = None
        if scale and tie:
            sx,sy,sz = scale
            ox,oy,oz, X0,Y0,Z0 = tie[:6]
            transform=(X0 - ox*sx, Y0 - oy*sy, sx, -sy)
        return arr, transform

###############################################################################
# Rendering and Camera
###############################################################################

class Camera:
    def __init__(self):
        self.cx = 0.0
        self.cy = 0.0
        self.zoom = 1.0
        self.flip_ramp = 0  # 0 or 1 (ASCII ramp direction)
        self.flip_x = False
        self.flip_y = False

    def pan(self, dx, dy):
        # Panning should follow the visual direction
        sx = -1 if self.flip_x else 1
        sy = -1 if self.flip_y else 1
        self.cx += dx * sx / self.zoom
        self.cy += dy * sy / self.zoom

    def zoom_at(self, factor, px, py, w, h):
        """Zoom relative to screen coordinates."""
        sx = (px - w/2)/self.zoom + self.cx
        sy = (py - h/2)/self.zoom + self.cy
        self.zoom *= factor
        self.cx = sx - (px - w/2)/self.zoom
        self.cy = sy - (py - h/2)/self.zoom


###############################################################################
# Drawing primitives
###############################################################################

def world_to_screen(x, y, cam, w, h):
    sx = (x - cam.cx) * cam.zoom
    sy = (y - cam.cy) * cam.zoom

    if cam.flip_x:
        sx = -sx
    if cam.flip_y:
        sy = -sy

    sx += w / 2
    sy += h / 2
    return int(round(sx)), int(round(sy))


def draw_geojson(stdscr, flat, cam, w, h):
    for kind, pts, props in flat:
        if kind == "point":
            x, y = world_to_screen(pts[0,0], pts[0,1], cam, w, h)
            if 0 <= y < h-1 and 0 <= x < w:
                stdscr.addch(y, x, ord('*'))
        elif kind == "line":
            for i in range(len(pts)-1):
                x1,y1=world_to_screen(pts[i,0],pts[i,1],cam,w,h)
                x2,y2=world_to_screen(pts[i+1,0],pts[i+1,1],cam,w,h)
                draw_line(stdscr,x1,y1,x2,y2,h,w)

def draw_line(stdscr, x1, y1, x2, y2, h, w):
    dx = abs(x2-x1)
    dy = -abs(y2-y1)
    sx = 1 if x1<x2 else -1
    sy = 1 if y1<y2 else -1
    err = dx+dy
    while True:
        if 0<=x1<w and 0<=y1<h-1:
            stdscr.addch(y1,x1,ord('.'))
        if x1==x2 and y1==y2: break
        e2=2*err
        if e2>=dy:
            err+=dy
            x1+=sx
        if e2<=dx:
            err+=dx
            y1+=sy

def draw_raster(stdscr, arr, cam, w, h):
    if arr.ndim==2:
        scaled = scale_to_ascii(arr, ASCII_RAMPS[cam.flip_ramp])
        ih, iw = scaled.shape
        for sy in range(h-1):
            for sx in range(w):
                wx = (sx - w/2)/cam.zoom + cam.cx
                wy = (sy - h/2)/cam.zoom + cam.cy
                ix = int(round(wx))
                iy = int(round(wy))
                if 0 <= iy < ih and 0 <= ix < iw:
                    stdscr.addch(sy, sx, scaled[iy, ix])
    elif arr.ndim==3 and arr.shape[2]>=3:
        gray = arr[..., :3].mean(axis=2)
        draw_raster(stdscr, gray, cam, w, h)

###############################################################################
# Measurement overlay
###############################################################################

class Measure:
    def __init__(self):
        self.a = None
        self.b = None
        self.active = False

    def toggle_point(self, x, y, cam, w, h):
        wx = (x - w/2)/cam.zoom + cam.cx
        wy = (y - h/2)/cam.zoom + cam.cy
        if not self.active:
            self.a = (wx, wy)
            self.active = True
        else:
            self.b = (wx, wy)
            self.active = False

    def render(self, stdscr, cam, w, h):
        if self.a:
            ax, ay = world_to_screen(self.a[0], self.a[1], cam, w, h)
            stdscr.addch(ay, ax, ord('A'))
        if self.b:
            bx, by = world_to_screen(self.b[0], self.b[1], cam, w, h)
            stdscr.addch(by, bx, ord('B'))
            dist = distance(self.a, self.b)
            stdscr.addstr(0, 0, f"Distance: {dist:.3f} units")

###############################################################################
# Layer abstraction
###############################################################################

class Layer:
    def __init__(self, name, data, ltype, transform=None):
        self.name = name
        self.data = data
        self.ltype = ltype  # 'raster' or 'geo'
        self.visible = True
        self.transform = transform

def load_layer(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in (".geojson", ".json"):
        feats = flatten_geojson(load_geojson(path))
        return Layer(os.path.basename(path), feats, "geo")
    elif ext in (".tif", ".tiff"):
        arr, transform = parse_tiff(path)
        return Layer(os.path.basename(path), arr, "raster", transform)
    else:
        raise ValueError("Unsupported file type: "+ext)

###############################################################################
# Main Curses Loop
###############################################################################

def draw_help(stdscr, h, w):
    help_text = [
        "↑↓←→  Pan view",
        "+ / -  Zoom in/out",
        "r      Reverse ASCII ramp",
        "m      Measure distance (toggle A/B)",
        "l      Cycle layer visibility",
        "h      Toggle this help",
        "q      Quit",
    ]
    for i, line in enumerate(help_text):
        stdscr.addstr(2+i, w//2-15, line)


###############################################################################
# Main Loop (continued)
###############################################################################

def main(stdscr, paths):
    curses.curs_set(0)
    cam = Camera()
    measure = Measure()
    layers = [load_layer(p) for p in paths]
    show_help = True
    layer_index = 0
    bInitAutoFit = False
    while True:
        stdscr.clear()
        h, w = stdscr.getmaxyx()
        
        if not bInitAutoFit:
            auto_fit_camera(cam, layers, w, h)
            bInitAutoFit = True
        # Draw layers
        for i, L in enumerate(layers):
            if not L.visible:
                continue
            try:
                if L.ltype == "raster":
                    draw_raster(stdscr, L.data, cam, w, h)
                elif L.ltype == "geo":
                    draw_geojson(stdscr, L.data, cam, w, h)
            except Exception as e:
                stdscr.addstr(0, 0, f"[Error drawing {L.name}: {e}]")
        # Measurement overlay
        measure.render(stdscr, cam, w, h)
        # HUD
        hud = (
            f"zoom={cam.zoom:.2f} "
            f"center=({cam.cx:.1f},{cam.cy:.1f}) "
            f"layer={layers[layer_index].name if layers else 'none'} "
            f"flip={'on' if cam.flip_ramp else 'off'} "
            f"xflip={'on' if cam.flip_x else 'off'} "
            f"yflip={'on' if cam.flip_y else 'off'}"
        )

        stdscr.addstr(h-1, 0, hud[: w - 1])
        if show_help:
            draw_help(stdscr, h, w)
        stdscr.refresh()

        key = stdscr.getch()
        if key in (ord("q"), 27):
            break
        elif key == ord("h"):
            show_help = not show_help
        elif key in (ord("+"), ord("=")):
            cam.zoom_at(1.2, w // 2, h // 2, w, h)
        elif key == ord("-"):
            cam.zoom_at(1 / 1.2, w // 2, h // 2, w, h)
        elif key == curses.KEY_LEFT:
            cam.pan(-5, 0)
        elif key == curses.KEY_RIGHT:
            cam.pan(5, 0)
        elif key == curses.KEY_UP:
            cam.pan(0, -2)
        elif key == curses.KEY_DOWN:
            cam.pan(0, 2)
        elif key == ord("r"):
            cam.flip_ramp = 1 - cam.flip_ramp
        elif key == ord("x"):
            cam.flip_x = not cam.flip_x
        elif key == ord("y"):
            cam.flip_y = not cam.flip_y

        elif key == ord("m"):
            y, x = curses.getsyx()
            measure.toggle_point(x, y, cam, w, h)
        elif key == ord("l"):
            if layers:
                layer_index = (layer_index + 1) % len(layers)
                layers[layer_index].visible = not layers[layer_index].visible

###############################################################################
# Entry
###############################################################################

def usage():
    print("Usage: python cursesGeoViewer.py <file1.geojson|file2.tif> [more files]")
    print("Controls:")
    print("  arrows  pan")
    print("  +/-     zoom")
    print("  m       measure distance")
    print("  l       toggle layer visibility")
    print("  r       reverse ASCII ramp")
    print("  h       toggle help")
    print("  q       quit")
    sys.exit(0)

def delver_geo_viewer(obj, ctx=None):
    """
    Delver-compatible entry point.
    Accepts:
      - single path,
      - list of paths,
      - Layer object.
    """
    import curses

    # Normalize like in the dispatcher
    if isinstance(obj, Layer):
        paths = [obj]
    elif isinstance(obj, str):
        paths = [obj]
    elif isinstance(obj, (list, tuple)):
        paths = obj
    else:
        raise ValueError("Unsupported object for delver_geo_viewer")

    curses.wrapper(main, paths)
    return ctx


if __name__ == "__main__":
    if len(sys.argv) < 2:
        usage()
    paths = sys.argv[1:]
    curses.wrapper(main, paths)

