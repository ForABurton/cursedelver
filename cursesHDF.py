#!/usr/bin/env python3
import curses
import numpy as np

# --------------------------------------------------------------------
# Node data model
# --------------------------------------------------------------------
class Node:
    def __init__(self, name, type, shape=None, children=None, data_loader=None, parent=None, depth=0, dtype=None):
        self.name = name
        self.type = type
        self.shape = shape
        self.children = children or []
        self.data_loader = data_loader
        self.parent = parent
        self.depth = depth
        self.dtype = dtype  # <-- ADD THIS LINE

        for ch in self.children:
            ch.parent = self


# --------------------------------------------------------------------
# Synthetic / mock MATLAB dictionary → Node converter
# (acts like a .mat file parser for this demo)
# --------------------------------------------------------------------
def _node_from_dict(name, obj, depth=0):
    if isinstance(obj, dict):
        node = Node(name, "struct", depth=depth)
        for k, v in obj.items():
            node.children.append(_node_from_dict(k, v, depth+1))
        return node

    if isinstance(obj, np.ndarray):
        return Node(name, "array", shape=obj.shape, data_loader=lambda obj=obj: obj,
                    depth=depth, dtype=str(obj.dtype))


    if isinstance(obj, list):
        node = Node(name, "group", depth=depth)
        for i, v in enumerate(obj):
            node.children.append(_node_from_dict(f"{name}_{i}", v, depth+1))
        return node

    # Scalar fallback
    return Node(name, type(obj).__name__, data_loader=lambda obj=obj: obj, depth=depth)


# High-level file abstraction
class HierarchicalFile:
    @classmethod
    def from_dict(cls, d):
        return cls(_node_from_dict("(root)", d, 0))

    def __init__(self, root):
        self.root = root

# --------------------------------------------------------------------
# Atmospheric soften rules
# --------------------------------------------------------------------
def soften_name(name, depth):
    if depth <= 0:
        return name
    s = name.lower()
    if depth == 1:
        return s
    s = ''.join(ch for ch in s if ch not in "aeiou")
    if depth == 2:
        return s
    s = ''.join('·' if ch.isdigit() else ch for ch in s)
    if depth == 3:
        return s
    return "░" * max(3, len(name)//2)

# --------------------------------------------------------------------
# Treemap (Squarify)
# --------------------------------------------------------------------
def squarify(weighted_nodes, x, y, w, h):
    if not weighted_nodes:
        return []

    vals = [max(n[1], 1e-9) for n in weighted_nodes]
    rects = []
    return _squarify(vals, [n for n,_ in weighted_nodes], x, y, w, h, rects)

def _squarify(values, nodes, x, y, w, h, out):
    if not values:
        return out
    if w < 5 or h < 3:
        return out

    total = sum(values)
    mid = 1
    row = values[:mid]
    while mid < len(values):
        old = worst(row, w, h, total)
        new = worst(values[:mid+1], w, h, total)
        if new > old:
            break
        mid += 1
        row = values[:mid]

    row_vals = values[:mid]
    row_nodes = nodes[:mid]
    row_sum = sum(row_vals)

    if w >= h:
        row_height = max(3, int(h * (row_sum / total)))
        cur_x = x
        for val, node in zip(row_vals, row_nodes):
            cell_w = max(5, int(w * (val / row_sum)))
            out.append((node, cur_x, y, cell_w, row_height))
            cur_x += cell_w
        return _squarify(values[mid:], nodes[mid:], x, y+row_height, w, h-row_height, out)

    else:
        row_width = max(5, int(w * (row_sum / total)))
        cur_y = y
        for val, node in zip(row_vals, row_nodes):
            cell_h = max(3, int(h * (val / row_sum)))
            out.append((node, x, cur_y, row_width, cell_h))
            cur_y += cell_h
        return _squarify(values[mid:], nodes[mid:], x+row_width, y, w-row_width, h, out)

def worst(row, w, h, total):
    s = sum(row)
    if s == 0:
        return 0
    big = max(row)
    small = min(row)
    return max((w*w*s*s)/(h*h*small*total), (h*h*small*total)/(w*w*s*s))

# --------------------------------------------------------------------
# Statistical array INSPECT
# --------------------------------------------------------------------
def inspect_array(stdscr, node):
    raw = node.data_loader()
    arr = np.asarray(raw)

    # 1D → 2D
    if arr.ndim == 1:
        arr = arr.reshape(-1, 1)
    # >2D → flatten first dimension
    elif arr.ndim > 2:
        arr = arr.reshape(arr.shape[0], -1)

    # Attempt numeric conversion if object dtype
    is_numeric = np.issubdtype(arr.dtype, np.number)
    if not is_numeric and arr.dtype == object:
        try:
            arr = arr.astype(float)
            is_numeric = True
        except:
            is_numeric = False

    flat = arr.ravel()

    if is_numeric and flat.size > 0:
        mn, mx = float(flat.min()), float(flat.max())
        mean, std = float(flat.mean()), float(flat.std())
        med = float(np.median(flat))
        q1, q3 = np.percentile(flat, [25, 75])

        blocks = "▁▂▃▄▅▆▇█"
        hist, _ = np.histogram(flat, bins=len(blocks))
        hist = hist / max(hist.max(), 1)
        spark = "".join(blocks[int(v*(len(blocks)-1))] for v in hist)
    else:
        mn = mx = mean = std = med = q1 = q3 = None
        spark = "(non-numeric data)"

    r0, c0 = 0, 0
    transposed = False
    shade = False

    while True:
        stdscr.clear()
        h, w = stdscr.getmaxyx()

        data = arr.T if transposed else arr
        rows, cols = data.shape

        stdscr.addstr(1, 2, node.name, curses.A_BOLD)
        stdscr.addstr(2, 2, f"type: array ({node.dtype})")
        stdscr.addstr(3, 2, f"shape: {data.shape}")

        if mn is not None:
            stdscr.addstr(5, 2, f"min/max: {mn:.3g} … {mx:.3g}")
            stdscr.addstr(6, 2, f"mean±std: {mean:.3g} ± {std:.3g}")
            stdscr.addstr(7, 2, f"median(iqr): {med:.3g} ({q1:.3g}–{q3:.3g})")
            stdscr.addstr(9, 2, spark)

        # Determine display region sizes dynamically
        base_y = 12
        base_x = 2
        available_h = max(1, h - base_y - 2)

        # Estimate cell width from small sample
        sample = data[min(r0, rows-1):min(r0+10, rows),
                      min(c0, cols-1):min(c0+10, cols)]

        def fmt(v):
            # Strings and Python objects
            if isinstance(v, (str, bytes)):
                s = v.decode() if isinstance(v, bytes) else v
                # compact long strings
                return s if len(s) <= 10 else s[:9] + "…"

            # Pure scalars (float, int etc.)
            if np.isscalar(v):
                try:
                    return f"{v:.3g}"
                except:
                    return str(v)

            # Anything structurally bigger than scalar
            return "[…]"


        cellw = max(len(fmt(v)) for v in sample.ravel()) + 1
        available_w = max(1, (w - base_x - 1) // cellw)

        ph = min(available_h, rows - r0)
        pw = min(available_w, cols - c0)

        sub = data[r0:r0+ph, c0:c0+pw]

        if shade and is_numeric and flat.size > 0 and mx > mn:
            # Normalize for shading
            norm = (sub - mn) / (mx - mn)
        else:
            norm = None

        for r in range(ph):
            for c in range(pw):
                v = fmt(sub[r, c]).rjust(cellw)
                if norm is not None:
                    level = int(norm[r, c] * 3)
                    attr = curses.color_pair(0) | (curses.A_DIM if level == 0 else curses.A_NORMAL)
                else:
                    attr = curses.A_NORMAL
                stdscr.addnstr(base_y + r, base_x + c*cellw, v, w - (base_x + c*cellw), attr)

        stdscr.addstr(h-1, 0,
            "arrows move   PgUp/PgDn jump   t transpose   h shade   u/q back")

        stdscr.refresh()

        key = stdscr.getch()

        if key in (ord('u'), ord('q'), 27):
            return

        elif key == curses.KEY_UP and r0 > 0:
            r0 -= 1
        elif key == curses.KEY_DOWN and r0 < rows - ph:
            r0 += 1
        elif key == curses.KEY_LEFT and c0 > 0:
            c0 -= 1
        elif key == curses.KEY_RIGHT and c0 < cols - pw:
            c0 += 1

        elif key == curses.KEY_PPAGE:  # PageUp
            r0 = max(0, r0 - ph)
        elif key == curses.KEY_NPAGE:  # PageDown
            r0 = min(rows - ph, r0 + ph)

        elif key == ord('t'):
            transposed = not transposed
            r0 = c0 = 0

        elif key == ord('h') and is_numeric:
            shade = not shade

def flatten_subtree(root):
    out = []
    def walk(node, depth):
        # store the node with a depth attribute used for indent/parallax
        node.depth = depth
        out.append(node)
        for ch in node.children or []:
            walk(ch, depth + 1)
    walk(root, 0)
    return out



def draw_staggered_tree(stdscr, nodes, cursor_index, scroll_pos):
    h, w = stdscr.getmaxyx()

    view_top = int(scroll_pos)
    view_height = h - 4  # leave top info + bottom bar

    start = max(0, min(view_top, len(nodes) - view_height))
    end = min(start + view_height, len(nodes))

    for screen_row, i in enumerate(range(start, end), 2):
        node = nodes[i]
        depth = node.depth

        x = 2 + depth * 3
        prefix = "↘ " if node.children else "· "
        text = prefix + node.name

        text = text[:max(0, w - x - 1)]

        # Depth fade instead of dimming everything equally
        fade = curses.A_NORMAL
        if depth >= 3:
            fade = curses.A_DIM
        elif depth == 1:
            fade = curses.A_NORMAL
        elif depth == 2:
            fade = curses.A_DIM

        attr = fade

        if i == cursor_index:
            attr |= curses.A_REVERSE

        stdscr.addnstr(screen_row, x, text, w - x - 1, attr)

    # ensure tree edges are cleared below end
    for clear_row in range(2 + (end-start), h - 1):
        stdscr.move(clear_row, 0)
        stdscr.clrtoeol()





# --------------------------------------------------------------------
# Tree mode
# --------------------------------------------------------------------
def tree_view(stdscr, node):
    flat = flatten_subtree(node)
    idx = 0
    scroll_pos = 0.0
    
    startIdx = 55

    while True:
        stdscr.clear()
        h, w = stdscr.getmaxyx()

        idx = max(0, min(idx, len(flat)-1))

        # Smooth drift scroll
        target = idx
        scroll_pos += (target - scroll_pos) * 0.15

        draw_staggered_tree(stdscr, flat, idx, scroll_pos)

        focus = flat[idx]
        stdscr.addstr(1, startIdx, f"name: {focus.name}")
        stdscr.addstr(2, startIdx, f"type: {focus.type}")

        if focus.shape:
            stdscr.addstr(3, startIdx, f"shape: {focus.shape}")

        # Show scalar or short string data preview
        if focus.data_loader is not None and not focus.children:
            try:
                val = focus.data_loader()
                if isinstance(val, (str, bytes)):
                    s = val.decode() if isinstance(val, bytes) else val
                    s = s if len(s) <= 60 else s[:57] + "…"
                    stdscr.addstr(5, startIdx, f"value: {s}")
                elif np.isscalar(val):
                    stdscr.addstr(5, startIdx, f"value: {val}")
            except:
                pass

        stdscr.addstr(h-1, 0, "↑↓ select   ENTER inspect/enter   TAB treemap   u up   q quit")
        stdscr.refresh()

        key = stdscr.getch()
        if key in (ord('Q'), 27):
            return ("QUIT", node)

        if key in (ord('q'), 27):
            return ("TREE", node)  # quit tree view normally
        elif key == ord('u'):
            # go to parent if possible
            if node.parent:
                return ("TREE", node.parent)
            else:
                # already at root → do nothing
                pass

        elif key == curses.KEY_UP:
            idx -= 1
        elif key == curses.KEY_DOWN:
            idx += 1
        elif key in (10,13):
            if focus.type == "array":
                inspect_array(stdscr, focus)
            elif focus.children:
                return ("TREE", focus)
        elif key == 9:
            return ("TREEMAP", node)




# --------------------------------------------------------------------
# Treemap mode
# --------------------------------------------------------------------
def treemap_view(stdscr, node):
    idx = 0
    grid_on = True
    while True:
        stdscr.clear()
        h, w = stdscr.getmaxyx()

        items = [(ch, len(ch.children) or 1) for ch in node.children]
        rects = squarify(items, 0, 0, w//2, h)
        idx = max(0, min(idx, len(rects)-1))

        for i, (nd, x, y, cw, ch) in enumerate(rects):
            label = soften_name(nd.name, nd.depth - node.depth)
            attr = curses.A_REVERSE if i==idx else curses.A_NORMAL
            label_x = x + max(0, (cw - len(label))//2)
            label_y = y + max(0, ch//2)
            try:
                stdscr.addstr(label_y, label_x, label[:max(cw,0)], attr)
            except: pass
            if grid_on:
                for xx in range(x, min(x+cw, w)): stdscr.addch(y+ch-1, xx, '─')
                for yy in range(y, min(y+ch, h)): stdscr.addch(yy, x+cw-1, '│')

            nd = rects[idx][0]
            info_x = w//2 + 2

            stdscr.addstr(1, info_x, f"name: {nd.name}")
            stdscr.addstr(2, info_x, f"type: {nd.type}")
            if nd.shape:
                stdscr.addstr(3, info_x, f"shape: {nd.shape}")

            # Show preview if this is a leaf node with data_loader
            if nd.data_loader is not None and not nd.children:
                try:
                    val = nd.data_loader()

                    # Strings or bytes
                    if isinstance(val, (str, bytes)):
                        s = val.decode() if isinstance(val, bytes) else val
                        s = s if len(s) <= 40 else s[:37] + "..."
                        stdscr.addstr(5, info_x, f"value: {s}")

                    # Scalars (numeric, bool, etc.)
                    elif np.isscalar(val):
                        stdscr.addstr(5, info_x, f"value: {val}")

                    # Small list of strings or numbers
                    elif isinstance(val, (list, tuple)) and len(val) > 0:
                        preview_items = []
                        for item in val[:6]:
                            if isinstance(item, (str, bytes)):
                                s = item.decode() if isinstance(item, bytes) else item
                                preview_items.append(s if len(s) <= 12 else s[:9] + "...")
                            elif np.isscalar(item):
                                preview_items.append(str(item))
                            else:
                                preview_items.append("…")
                        s = ", ".join(preview_items)
                        if len(val) > 6:
                            s += ", ..."
                        stdscr.addstr(5, info_x, f"value: [{s}]")

                except Exception:
                    pass

        stdscr.addstr(h-1, 0, "←↑↓→ move   ENTER open   TAB tree   g grid   u up")
        stdscr.refresh()

        key = stdscr.getch()

        if key in (ord('Q')):
            return ("QUIT", node)
        elif key in (27, ord('q')):
            return ("TREEMAP", node)  # exit mode normally
        elif key == ord('u'):
            if node.parent:
                return ("TREEMAP", node.parent)
            else:
                pass

        elif key == curses.KEY_LEFT: idx -= 1
        elif key == curses.KEY_RIGHT: idx += 1
        elif key == curses.KEY_UP: idx -= 1
        elif key == curses.KEY_DOWN: idx += 1
        elif key == ord('g'): grid_on = not grid_on
        elif key in (10,13):
            if nd.type == "array": inspect_array(stdscr, nd)
            elif nd.children: return ("TREEMAP", nd)
        elif key == 9: return ("TREE", node)

# --------------------------------------------------------------------
# Main UI loop
# --------------------------------------------------------------------

def main(stdscr, root):
    mode = "TREE"
    focus = root
    while True:
        if mode == "TREE":
            mode, focus = tree_view(stdscr, focus)
        elif mode == "TREEMAP":
            mode, focus = treemap_view(stdscr, focus)

        if mode == "QUIT":
            break



def main2(stdscr, root):
    mode = "TREE"
    focus = root
    while True:
        if mode == "TREE":
            mode, focus = tree_view(stdscr, focus)
        elif mode == "TREEMAP":
            mode, focus = treemap_view(stdscr, focus)
        elif mode == "UP":
            if focus.depth > 0:
                # walk up
                # (we find parent by searching — ok for demo)
                def find_parent(n, target):
                    if target in n.children: return n
                    for c in n.children:
                        p = find_parent(c, target)
                        if p: return p
                parent = find_parent(root, focus)
                focus = parent or focus
                mode = "TREE"
            else:
                mode = "TREE"

# --------------------------------------------------------------------
# Demo dataset (mock .mat)
# --------------------------------------------------------------------
# --------------------------------------------------------------------
# More interesting mock "matfile" for demonstration
# --------------------------------------------------------------------
import numpy as np

def fake_ecg(n_samples):
    t = np.linspace(0, 10, n_samples)
    return 0.6*np.sin(2*np.pi*1.2*t) + 0.05*np.random.randn(n_samples)

def fake_spikes(n_neurons, n_time):
    spikes = np.random.poisson(0.02, (n_neurons, n_time))
    return spikes

def fake_image_stack(z, y, x):
    base = np.linspace(0, 1, y*x).reshape(y, x)
    return np.array([base + 0.05*np.random.randn(y,x) for _ in range(z)])

mock = {
    "experiment_info": {
        "id": "SUBJ_0142",
        "age": 29,
        "sex": "F",
        "session_date": "2025-01-18",
        "equipment": {
            "ecg_model": "CardioTrace X400",
            "microscopy": "Leica SP8",
            "amplifier_gain": 2000,
        },
        "notes": "Subject calm, baseline stable, mild caffeine intake reported."
    },

    "sessions": {
        "session_1": {
            "ecg_raw": fake_ecg(4000),                         # time series
            "heart_rate_estimate": np.array([72.5]),           # scalar array
            "neural_spikes": fake_spikes(12, 1500),            # neurons × time
            "stimuli_timestamps": np.random.randint(0, 1500, (12,)),
            "labels": ["baseline", "stim", "stim", "recovery"]
        },
        "session_2": {
            "ecg_raw": fake_ecg(3500),
            "neural_spikes": fake_spikes(16, 2000),
            "comments": "Movement artifacts present in final third of recording."
        }
    },

    "imaging": {
        "calcium_stack": fake_image_stack(8, 64, 64),         # z × y × x
        "roi_masks": np.random.randint(0, 2, (5, 64, 64)),    # 5 ROIs
        "max_projection": lambda: np.max(fake_image_stack(8,64,64), axis=0)
    },

    "parameters": {
        "sampling_rate_ecg": 1000,
        "sampling_rate_spikes": 200,
        "roi_threshold": 0.25,
        "analysis_flags": {
            "detrend_ecg": True,
            "normalize_spikes": False,
            "motion_correction": True
        }
    },

    "raw_reference_signal": np.random.randn(2000)
}

def assign_parents(node, parent=None):
    node.parent = parent
    for ch in node.children:
        assign_parents(ch, node)



if __name__ == "__main__":
    hf = HierarchicalFile.from_dict(mock)
    assign_parents(hf.root)
    curses.wrapper(main, hf.root)



# --------------------------------------------------------------------
# Delver integration entry point
# --------------------------------------------------------------------
def delver_hdf_viewer(ctx):
    """
    Delver viewer entry point for HDF5-like hierarchical data.
    ctx: a DelveContext (ctx.current is the object to visualize)
    """
    import curses

    obj = ctx.current

    # Normalize object to Node
    if isinstance(obj, HierarchicalFile):
        root = obj.root
    elif isinstance(obj, Node):
        root = obj
    elif isinstance(obj, dict):
        root = _node_from_dict("(root)", obj)
    else:
        raise TypeError(f"Unsupported type for HDF5 viewer: {type(obj)}")

    assign_parents(root)

    # Run the curses UI
    curses.wrapper(main, root)

    # When user quits, hand control back to Delver
    return ctx



