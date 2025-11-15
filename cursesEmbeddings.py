#!/usr/bin/env python3
"""
cursesEmbeddings.py
------------------------
Full interactive terminal embedding explorer with 2D/3D ASCII visualization.

Features:
 - Accepts numeric or text embeddings.
 - Auto-detects SentenceTransformers, FastText, UMAP, t-SNE, PCA, PyTorch AE.
 - Interactive curses viewer: zoom, pan, rotate, select, search, cluster.
 - Press ENTER to "delve" into a selected embedding (if cursedelvermeta present).
 - Optional collaborative camera sync (if cursedelvercollab available).
 - Graceful fallback and clear status UI.
"""

import os, sys, math, curses, time, importlib, textwrap, traceback
import numpy as np


class Camera:
    def __init__(self, zoom=1.0, pan_x=0.0, pan_y=0.0):
        self.log_zoom = math.log(zoom)
        self.pan = np.array([pan_x, pan_y], dtype=float)

    @property
    def zoom(self):
        return math.exp(self.log_zoom)

    def zoom_in(self, factor=1.2):
        self.log_zoom += math.log(factor)

    def zoom_out(self, factor=1.2):
        self.log_zoom -= math.log(factor)


    def _zoom_change(self, mult, cursor):
        new_zoom = self.zoom * mult
        if new_zoom < 0.01:
            return

        # pivot = cursor as world coords
        pivot = cursor.copy()

        # move camera pan so the cursor stays still
        self.pan = (self.pan - pivot * self.zoom) / self.zoom * new_zoom + pivot * new_zoom

        self.zoom = new_zoom



    def move(self, dx, dy):
        self.pan += np.array([dx, dy])

    def apply(self, pts):
        """
        pts: Nx2 in projected coordinates.
        Returns Nx2 in "camera space":
            - zoom applied
            - pan applied
        """
        z = self.zoom
        return pts * z + self.pan



##########################################################################
# Discovery and Adaptive Embedding Backend
##########################################################################

def discover_backend():
    libs = {}
    for name, pkg in [
        ("sklearn", "sklearn.decomposition"),
        ("tsne", "sklearn.manifold"),
        ("umap", "umap"),
        ("torch", "torch"),
        ("sentencetransformers", "sentence_transformers"),
        ("fasttext", "fasttext"),
    ]:
        libs[name] = importlib.util.find_spec(pkg) is not None
    return libs


def compute_text_embeddings(texts, libs):
    """Compute embeddings from text."""
    if libs.get("sentencetransformers"):
        from sentence_transformers import SentenceTransformer
        try:
            model = SentenceTransformer("all-MiniLM-L6-v2")
        except Exception:
            ans = input("Download 'all-MiniLM-L6-v2'? [y/N] ").lower()
            if not ans.startswith("y"):
                raise RuntimeError("Model not available.")
            model = SentenceTransformer("all-MiniLM-L6-v2")
        return np.array(model.encode(texts))
    elif libs.get("fasttext"):
        import fasttext
        path = os.path.expanduser("~/.fasttext/wiki.en.bin")
        if not os.path.exists(path):
            print("FastText model missing; using random vectors.")
            rng = np.random.default_rng(0)
            return rng.normal(size=(len(texts), 64))
        ft = fasttext.load_model(path)
        return np.vstack([ft.get_sentence_vector(t) for t in texts])
    else:
        rng = np.random.default_rng(0)
        print("No text embedding backend found. Using random embeddings.")
        return rng.normal(size=(len(texts), 64))


def project(X, method="pca", n_components=3, libs=None):
    libs = libs or discover_backend()
    try:
        if method == "pca" and libs.get("sklearn"):
            from sklearn.decomposition import PCA
            return PCA(n_components=n_components).fit_transform(X)
        elif method == "tsne" and libs.get("tsne"):
            from sklearn.manifold import TSNE
            return TSNE(n_components=n_components, init="pca").fit_transform(X)
        elif method == "umap" and libs.get("umap"):
            import umap
            return umap.UMAP(n_components=n_components).fit_transform(X)
        elif method == "autoencoder" and libs.get("torch"):
            import torch, torch.nn as nn
            class AE(nn.Module):
                def __init__(self, d_in, d_lat=3):
                    super().__init__()
                    self.enc = nn.Sequential(nn.Linear(d_in, 64), nn.ReLU(), nn.Linear(64, d_lat))
                    self.dec = nn.Sequential(nn.Linear(d_lat, 64), nn.ReLU(), nn.Linear(64, d_in))
                def forward(self, x): return self.dec(self.enc(x))
            ae = AE(X.shape[1])
            x_t = torch.tensor(X, dtype=torch.float32)
            opt = torch.optim.Adam(ae.parameters(), lr=1e-3)
            for _ in range(25):
                opt.zero_grad(); loss=((ae(x_t)-x_t)**2).mean(); loss.backward(); opt.step()
            with torch.no_grad():
                return ae.enc(x_t).numpy()
        else:
            raise RuntimeError
    except Exception:
        traceback.print_exc()
        from sklearn.decomposition import PCA
        return PCA(n_components=n_components).fit_transform(X)

##########################################################################
# ASCII Rendering Helpers
##########################################################################
def normalize_coords(pts_cam, w, h):
    xs = (pts_cam[:,0] + w/2).astype(int)
    ys = (pts_cam[:,1] + h/2).astype(int)
    return xs, ys

    
def normalize_single_point(pt, pts, w, h):
    # pts = cloud points in camera space
    x_all = pts[:,0]
    y_all = pts[:,1]

    x = pt[0]
    y = pt[1]

    xs = int((x - x_all.min()) / (x_all.ptp() + 1e-6) * (w - 3))
    ys = int((y - y_all.min()) / (y_all.ptp() + 1e-6) * (h - 3))

    return xs, ys


def render_ascii_2d(stdscr, pts, labels=None, camera=None,
                    highlight=None, cursor=None):
    h, w = stdscr.getmaxyx()
    stdscr.clear()

    # Apply camera transform
    pts_cam = camera.apply(pts[:, :2])
    xi, yi = normalize_coords(pts_cam, w, h)

    # Draw all points
    for i, (x, y) in enumerate(zip(xi, yi)):
        if labels is None:
            ch = "*"
            attr = curses.A_NORMAL
        else:
            lab = str(labels[i])
            try:
                cid = int(''.join([c for c in lab if c.isdigit()]))
            except:
                cid = abs(hash(lab)) % 16

            cluster_symbols = "123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
            ch = cluster_symbols[cid % len(cluster_symbols)]

            if curses.has_colors():
                cid_pair = (cid % 7) + 1
                try:
                    curses.init_pair(cid_pair, cid_pair, 0)
                except curses.error:
                    pass
                attr = curses.color_pair(cid_pair)
            else:
                attr = curses.A_NORMAL

        if highlight == i:
            attr |= curses.A_REVERSE

        try:
            stdscr.addch(y, x, ch, attr)
        except curses.error:
            pass

    if cursor is not None:
        # apply camera to the entire cloud
        pts_cam = camera.apply(pts[:, :2])
        x_all = pts_cam[:,0]
        y_all = pts_cam[:,1]

        # apply camera to cursor
        cur_cam = camera.apply(cursor.reshape(1,2))[0]
        cx = int(cur_cam[0] + w/2)
        cy = int(cur_cam[1] + h/2)


        if 0 <= cx < w and 0 <= cy < h:
            try:
                stdscr.addch(cy, cx, "+", curses.A_BOLD)
            except curses.error:
                pass


    stdscr.refresh()



def render_ascii_3d(stdscr, pts, rot, camera=None, **kwargs):
    rx, ry = rot

    R = np.array([
        [math.cos(ry), 0, math.sin(ry)],
        [math.sin(rx)*math.sin(ry), math.cos(rx), -math.sin(rx)*math.cos(ry)],
        [-math.cos(rx)*math.sin(ry), math.sin(rx), math.cos(rx)*math.cos(ry)]
    ])

    proj = (pts @ R.T)[:, :2]
    render_ascii_2d(stdscr, proj, camera=camera, **kwargs)


##########################################################################
# Search, Filter, Selection, Clustering
##########################################################################

def find_nearest_screen(pts, cursor, camera, w, h):
    """
    pts: Nx2 projected world points
    cursor: (2,) world coords
    camera: Camera()
    returns index of nearest point in SCREEN space
    """
    # world → camera
    pts_cam = camera.apply(pts)

    # camera → screen
    px, py = normalize_coords(pts_cam, w, h)

    # cursor world → camera
    cur_cam = camera.apply(cursor.reshape(1, 2))[0]

    # cursor camera → screen
    cx, cy = normalize_coords(cur_cam.reshape(1, 2), w, h)
    cx, cy = cx[0], cy[0]

    # compute distance in screen space
    d = np.sqrt((px - cx)**2 + (py - cy)**2)
    return int(np.argmin(d))



def filter_by_text(labels, query):
    if labels is None or not query:
        return np.ones(len(labels) if labels is not None else 1, bool)
    mask = np.array([query.lower() in str(l).lower() for l in labels])
    return mask


def run_clustering(X, k=8):
    try:
        from sklearn.cluster import KMeans
        k = min(k, max(1, len(X)//2))
        c = KMeans(n_clusters=k, n_init="auto").fit_predict(X)
        return [int(i) for i in c]      # return ints, not strings
    except Exception:
        print("Clustering unavailable.")
        return None

def find_nearest(pts_world, cursor_world, camera):
    # Convert world → camera
    pts_cam = camera.apply(pts_world[:, :2])
    cur_cam = camera.apply(cursor_world.reshape(1,2))[0]
    
    d = np.linalg.norm(pts_cam - cur_cam, axis=1)
    return int(np.argmin(d))


##########################################################################
# Interactive Viewer
##########################################################################

def viewer(stdscr, X, labels=None):
    curses.curs_set(0)
    libs = discover_backend()
    proj_methods = ["pca"]
    stdscr.keypad(True)
    #if libs.get("tsne"): proj_methods.append("tsne")
    if libs.get("umap"): proj_methods.append("umap")
    if libs.get("torch"): proj_methods.append("autoencoder")

    method = proj_methods[0]
    zoom = 1.0
    offset = [0.0, 0.0]
    rot = [0.0, 0.0]
    mode = "2d"
    highlight = None
    query = ""
    filtered = np.ones(len(X), bool)
    cursor = np.array([0.0, 0.0])   # projected 2D coordinates
    cursor_speed = 0.1              # tweak speed as desired
    cursor_speed = 0.1
    cursor_speed_min, cursor_speed_max = 0.01, 5.0

    clusters = None
    selected_idx = None
    
    camera = Camera()

    pts = project(X, method, n_components=3, libs=libs)

    while True:
        h, w = stdscr.getmaxyx()
        visible = pts[filtered]
        lbls = np.array(labels)[filtered] if labels is not None else None
        try:
            if mode == "2d":
                render_ascii_2d(
                    stdscr,
                    visible[:, :2],
                    labels=lbls,
                    camera=camera,
                    highlight=highlight,
                    cursor=cursor
                )

            else:
                render_ascii_3d(
                    stdscr,
                    visible,
                    rot,
                    camera=camera,
                    labels=lbls,
                    highlight=highlight,
                    cursor=cursor
                )

        except curses.error:
            pass

        # -----------------------------
        # HUD DEBUG INFO
        # -----------------------------
        cur_world = cursor.copy()
        cur_cam = camera.apply(cursor.reshape(1, 2))[0]

        cur_scr_x = int(cur_cam[0] + w//2)
        cur_scr_y = int(cur_cam[1] + h//2)

        pw = visible[:, :2]                      # points (world coords)
        pc = camera.apply(pw)                    # points (camera coords)
        ps_x, ps_y = normalize_coords(pc, w, h)  # points (screen coords)

        # Highlighted point coords (all spaces)
        if highlight is not None and highlight < len(visible):
            hpw = pw[highlight]
            hpc = pc[highlight]
            hps_x = ps_x[highlight]
            hps_y = ps_y[highlight]
            hlab = labels[highlight] if labels is not None else "N/A"
        else:
            hpw = hpc = None
            hps_x = hps_y = None
            hlab = None

        hud_lines = [
            f"[{mode}] {method}",
            f"ZOOM={camera.zoom:.4f}  PAN=({camera.pan[0]:.3f},{camera.pan[1]:.3f})",
            f"CURSOR STEP={cursor_speed:.3f}",


#            f"CUR world=({cur_world[0]:.3f},{cur_world[1]:.3f})",
#            f"CUR camera=({cur_cam[0]:.3f},{cur_cam[1]:.3f})",
#            f"CUR screen=({cur_scr_x},{cur_scr_y})",
#            f"WORLD  pts min=({pw[:,0].min():.3f},{pw[:,1].min():.3f}) "
#            f"max=({pw[:,0].max():.3f},{pw[:,1].max():.3f})",
#            f"CAMERA pts min=({pc[:,0].min():.3f},{pc[:,1].min():.3f}) "
#            f"max=({pc[:,0].max():.3f},{pc[:,1].max():.3f})",
#            f"SCREEN pts min=({ps_x.min()},{ps_y.min()}) max=({ps_x.max()},{ps_y.max()})",
        ]

        if hlab is not None:
            hud_lines += [
                f"HIL world=({hpw[0]:.3f},{hpw[1]:.3f})",
                f"HIL camera=({hpc[0]:.3f},{hpc[1]:.3f})",
                f"HIL screen=({hps_x},{hps_y})",
                f"HIL label={hlab}",
            ]

        # Draw HUD lines starting at the top
        for i, line in enumerate(hud_lines):
            if i < h - 2:
                stdscr.addstr(i, 0, line[:w-1])

        stdscr.addstr(h-1, 0,
            "↑↓←→ move/rot  +/- zoom  m 2D/3D  p proj  / search  c cluster  SPACE select  ENTER inspect  q quit  [/] step"
        )

        k = stdscr.getch()
        if k in (ord('q'), 27):
            break
        elif k == ord('m'):
            mode = "3d" if mode == "2d" else "2d"
        elif k == ord('p'):
            i = (proj_methods.index(method)+1) % len(proj_methods)
            method = proj_methods[i]
            pts = project(X, method, n_components=3, libs=libs)
        # Zoom in
        elif k in (ord('+'), ord('=')):
            camera.zoom_in(1.25)

        # Zoom out
        elif k in (ord('-'), curses.KEY_BTAB):  # KEY_BTAB catches shifted minus on some terms
            camera.zoom_out(1.25)


        # -------------------------------------------------
        # Cloud movement (camera pan) with ARROWS (in 2D)
        # Rotation with ARROWS (in 3D)
        # -------------------------------------------------
        elif k == curses.KEY_LEFT:
            if mode == "2d":
                camera.move(-2, 0)
            else:
                rot[1] += 0.1

        elif k == curses.KEY_RIGHT:
            if mode == "2d":
                camera.move(2, 0)
            else:
                rot[1] -= 0.1

        elif k == curses.KEY_DOWN:
            if mode == "2d":
                camera.move(0, -1)
            else:
                rot[0] -= 0.1

        elif k == curses.KEY_UP:
            if mode == "2d":
                camera.move(0, 1)
            else:
                rot[0] += 0.1

        # -------------------------------------------------
        # Cursor movement with WASD
        # -------------------------------------------------
        elif k == ord('a'):  # left
            cursor[0] -= 4*cursor_speed

        elif k == ord('d'):  # right
            cursor[0] += 4*cursor_speed

        elif k == ord('w'):  # up
            cursor[1] -= 4*cursor_speed

        elif k == ord('s'):  # down
            cursor[1] += 4*cursor_speed
        # Adjust cursor step size
        elif k == ord('['):
            cursor_speed = max(cursor_speed_min, cursor_speed / 1.5)
        elif k == ord(']'):
            cursor_speed = min(cursor_speed_max, cursor_speed * 1.5)


        elif k == ord('/'):
            curses.echo()
            stdscr.addstr(h-3, 0, "Search: ")
            query = stdscr.getstr(h-3, 8, 40).decode("utf-8")
            curses.noecho()
            filtered = filter_by_text(labels, query)
        elif k == ord('c'):
            clusters = run_clustering(X)
            if clusters is not None:
                labels = clusters
        elif k == ord(' '):
            hi = find_nearest(pts, cursor, camera)
            highlight = hi if highlight != hi else None

        elif k in (10, 13):  # ENTER
            if highlight is not None and labels is not None:
                try:
                    from cursedelvermeta import delve
                    curses.endwin()
                    delve(labels[highlight])
                    time.sleep(0.5)
                    curses.doupdate()
                except Exception:
                    pass

##########################################################################
# Entry and Demo
##########################################################################

def demo_data():
    texts = ["apple", "banana", "car", "truck", "train", "fruit", "vehicle", "orange", "bike", "airplane"]
    libs = discover_backend()
    X = compute_text_embeddings(texts, libs)
    return X, texts


def delver_embedding_viewer(obj, ctx=None):
    """
    Delver-compatible entry point.
    Accepts:
        - ndarray embeddings
        - (X, labels)
        - .npy file
    """
    import numpy as np
    X, labels = None, None

    if isinstance(obj, (tuple, list)) and len(obj) == 2:
        X, labels = obj
        X = np.asarray(X)
        labels = list(labels)
    elif isinstance(obj, str) and obj.endswith(".npy"):
        X = np.load(obj)
        labels = [f"pt{i}" for i in range(len(X))]
    else:
        X = np.asarray(obj)
        labels = [f"pt{i}" for i in range(len(X))]

    curses.wrapper(viewer, X, labels)
    return ctx


if __name__ == "__main__":
    if len(sys.argv) > 1:
        path = sys.argv[1]
        if os.path.exists(path) and path.endswith(".npy"):
            X = np.load(path)
            labels = [f"pt{i}" for i in range(len(X))]
        else:
            raise SystemExit(f"File not found or unsupported format: {path}")
    else:
        X, labels = demo_data()

    curses.wrapper(viewer, X, labels)

