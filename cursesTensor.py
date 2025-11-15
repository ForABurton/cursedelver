#!/usr/bin/env python3
import curses
import numpy as np


def outline_mask(arr):
    h, w = arr.shape
    mask = np.zeros_like(arr, dtype=bool)
    if h > 0 and w > 0:
        mask[0, :] = True
        mask[-1, :] = True
        mask[:, 0] = True
        mask[:, -1] = True
    return mask


def soften(s, layer):
    s = str(s)
    if layer == 0:
        return s
    if layer == 1:
        return s.lower()
    if layer == 2:
        return s.lower().replace("0", ".")
    return s


def shadowify(s, layer, shadows_enabled):
    if not shadows_enabled:
        return s
    if layer == 0:
        return s + "."
    if layer == 1:
        return s + "░"
    if layer == 2:
        return s + "▒"
    return s


def perspective_3layer_numeric(front, mid, back,
                               k, base_y, base_x,
                               row_offset, col_offset,
                               dx, dy):

    def to_str_grid(arr):
        arr = np.asarray(arr)
        str_grid = arr.astype(str)
        cw = max(len(s) for row in str_grid for s in row) + 2
        grid = [[s.center(cw) for s in row] for row in str_grid]
        return grid, cw

    g0, cw0 = to_str_grid(front)
    g1, cw1 = to_str_grid(mid)
    g2, cw2 = to_str_grid(back)
    cell_width = max(cw0, cw1, cw2)

    cmds = []

    def project(grid, ox, oy, layer_id):
        for r, row in enumerate(grid):
            for c, val in enumerate(row):
                y = base_y + r + oy
                x = base_x + c * cell_width + ox
                cmds.append((y, x, val, layer_id, r, c))

    project(g2, 2 * dx, 2 * dy, 2)
    project(g1,     dx,     dy, 1)
    project(g0,      0,      0, 0)

    rows, cols = front.shape

    for r in range(rows):
        label = f"row={r+row_offset}"
        cmds.append((base_y + r, base_x - len(label) - 2, label, None, None, None))

    bottom_y = base_y + rows + 1
    for c in range(cols):
        label = f"col={c+col_offset}"
        cmds.append((bottom_y, base_x + c * cell_width, label.center(cell_width), None, None, None))

    depth_labels = [
        (base_y, base_x,            f"k={k}"),
        (base_y + dy, base_x + dx,  f"k+1={k+1}"),
        (base_y + 2*dy, base_x + 2*dx, f"k+2={k+2}")
    ]
    for y, x, text in depth_labels:
        cmds.append((y, x - len(text) - 1, text, None, None, None))

    arrow = [
        (base_y,              base_x - 2,          "▲"),
        (base_y + dy,         base_x + dx - 2,     "▲"),
        (base_y + 2*dy,       base_x + 2*dx - 2,   "▲"),
        (base_y + 2*dy - 1,   base_x + 2*dx + 1,   "< depth >")
    ]
    for y, x, text in arrow:
        cmds.append((y, x, text, None, None, None))

    return cmds, cell_width


def three_slices(tensor, depth_axis, display_axes,
                 k, row_offset, col_offset,
                 max_rows, max_cols):

    ra, ca = display_axes
    max_depth = tensor.shape[depth_axis]

    k1 = min(k + 1, max_depth - 1)
    k2 = min(k + 2, max_depth - 1)

    idx_base = []
    for ax in range(tensor.ndim):
        if ax == depth_axis:
            idx_base.append(None)
        elif ax in (ra, ca):
            idx_base.append(slice(None))
        else:
            idx_base.append(0)

    def at(depth):
        idx = idx_base.copy()
        idx[depth_axis] = depth
        arr = tensor[tuple(idx)]
        return arr[row_offset:row_offset+max_rows,
                   col_offset:col_offset+max_cols]

    front = at(k)
    mid   = at(k1)
    back  = at(k2)

    return front, mid, back, outline_mask(front), outline_mask(mid), outline_mask(back)


def axis_picker(stdscr, tensor, display_axes, depth_axis):
    curses.curs_set(0)
    axes = list(range(tensor.ndim))
    stage = 0
    sel = 0

    while True:
        stdscr.clear()
        h, w = stdscr.getmaxyx()
        stdscr.addstr(1, 2, f"Tensor shape: {tensor.shape}")
        stdscr.addstr(3, 2, ["Select depth axis:",
                             "Select row axis:",
                             "Select column axis:"][stage])

        for i, ax in enumerate(axes):
            marker = "→" if i == sel else " "
            stdscr.addstr(5+i, 4, f"{marker} {i}: dim={tensor.shape[ax]}")

        stdscr.addstr(h-2, 2, "↑↓ move   Enter select   q cancel")
        stdscr.refresh()

        key = stdscr.getch()
        if key in (ord('q'), 27):
            return display_axes, depth_axis
        elif key == curses.KEY_UP:
            sel = (sel - 1) % len(axes)
        elif key == curses.KEY_DOWN:
            sel = (sel + 1) % len(axes)
        elif key in (curses.KEY_ENTER, 10, 13):
            chosen = axes[sel]
            if stage == 0:
                depth_axis = chosen
                stage = 1
            elif stage == 1:
                if chosen == depth_axis:
                    curses.beep()
                else:
                    display_axes = [chosen, display_axes[1]]
                    stage = 2
            elif stage == 2:
                if chosen == depth_axis or chosen == display_axes[0]:
                    curses.beep()
                else:
                    display_axes = [display_axes[0], chosen]
                    return display_axes, depth_axis


def render_projection(stdscr, h, w, cr, cc, front, mid, back, mode):
    panel_w = max(20, min(40, w // 3))
    x0 = w - panel_w
    vals = [
        ("k",   front[cr, cc]),
        ("k+1", mid[cr, cc]),
        ("k+2", back[cr, cc])
    ]

    nums = np.array([v for _, v in vals], dtype=float)
    mn, mx = nums.min(), nums.max()
    rng = max(mx - mn, 1)

    y = 1
    stdscr.addstr(y, x0, "Projection (p to toggle)".ljust(panel_w))
    y += 2

    if mode == 0:
        for depth, v in vals:
            line = f"{depth:<3} {str(v)}"
            stdscr.addstr(y, x0, line[:panel_w])
            y += 1

    elif mode == 1:
        for depth, v in vals:
            bars = "█" * max(1, int(abs(v) / (mx if mx != 0 else 1) * (panel_w - 6)))
            line = f"{depth:<3} {bars}"
            stdscr.addstr(y, x0, line[:panel_w])
            y += 1

    elif mode == 2:
        chars = "▁▂▃▄▅▆▇█"
        for depth, v in vals:
            idx = int((v - mn) / rng * (len(chars)-1))
            line = f"{depth:<3} {chars[idx]}"
            stdscr.addstr(y, x0, line[:panel_w])
            y += 1

    elif mode == 3:
        norm = (nums - mn) / rng
        for (depth, _), nv in zip(vals, norm):
            bars = "█" * max(1, int(nv * (panel_w - 6)))
            line = f"{depth:<3} {bars}"
            stdscr.addstr(y, x0, line[:panel_w])
            y += 1


def perspective_mode(stdscr, tensor, display_axes, depth_axis, cr, cc, proj_on, proj_mode):
    curses.curs_set(0)
    stdscr.keypad(True)

    curses.start_color()
    curses.init_pair(1, curses.COLOR_WHITE, curses.COLOR_BLACK)
    curses.init_pair(2, curses.COLOR_CYAN,  curses.COLOR_BLACK)
    curses.init_pair(3, curses.COLOR_BLUE,  curses.COLOR_BLACK)

    k = 0
    row_offset = 0
    col_offset = 0

    transparency_mode = 1
    shadows_enabled = False

    while True:
        stdscr.clear()
        h, w = stdscr.getmaxyx()
        
        # Status line in perspective mode
        stdscr.addstr(0, 0,
            f"shape={tensor.shape}  depth={k}  axes(d={depth_axis},r={display_axes[0]},c={display_axes[1]})"
        )


        usable_h = h - 4
        usable_w = w - (8 if not proj_on else 48)

        if proj_on:
            usable_w = max(8, w - max(20, min(40, w//3)) - 4)

        example_slice = tensor[tuple(
            slice(None) if i in display_axes else 0
            for i in range(tensor.ndim)
        )]

        cell_w = max(len(str(x)) for x in example_slice.flatten()) + 2
        dx = max(4, cell_w + 1)
        dy = -2

        max_cols = max(1, (usable_w - 4*dx) // cell_w)
        max_rows = max(1, usable_h + 2*dy)

        front, mid, back, mf0, mf1, mf2 = three_slices(
            tensor, depth_axis, display_axes,
            k, row_offset, col_offset,
            max_rows, max_cols
        )

        cr = max(0, min(cr, front.shape[0]-1))
        cc = max(0, min(cc, front.shape[1]-1))

        rows, cols = front.shape

        vertical_span = rows + abs(2*dy)
        base_y = max(1, (h - vertical_span) // 2)

        horizontal_span = cols * cell_w + 2 * abs(dx)
        base_x = max(1, (usable_w - horizontal_span) // 2) + 2

        cmds, _ = perspective_3layer_numeric(
            front, mid, back,
            k,
            base_y=base_y,
            base_x=base_x,
            row_offset=row_offset,
            col_offset=col_offset,
            dx=dx, dy=dy
        )

        for y, x, text, layer, rr, cc_ in cmds:
            if 0 <= y < h and 0 <= x < w:
                if layer is None:
                    try:
                        stdscr.addstr(y, x, text, curses.color_pair(1))
                    except:
                        pass
                    continue

                t = shadowify(text, layer, shadows_enabled)
                attr = curses.color_pair({0:1,1:2,2:3}[layer])

                if rr == cr and cc_ == cc:
                    if layer == 0:
                        attr |= curses.A_REVERSE
                    elif layer == 1:
                        attr |= curses.A_UNDERLINE
                    elif layer == 2:
                        attr |= curses.A_DIM

                try:
                    if transparency_mode == 0:
                        stdscr.addstr(y, x, t, attr)
                    elif transparency_mode == 1:
                        stdscr.addstr(y, x, t, attr)
                    elif transparency_mode == 2:
                        masks = [mf0, mf1, mf2]
                        if layer != 0 and not masks[layer][rr, cc_]:
                            continue
                        stdscr.addstr(y, x, t, attr)
                    elif transparency_mode == 3:
                        stdscr.addstr(y, x, soften(t, layer), curses.color_pair(1))
                except:
                    pass

        if proj_on and front.size > 0:
            render_projection(stdscr, h, w, cr, cc, front, mid, back, proj_mode)

        mode_names = ["full", "ghost", "outline", "blend"]
        status = f"[Perspective:{mode_names[transparency_mode]}] cursor=({cr},{cc}) projection={'on' if proj_on else 'off'} depth={k}/{tensor.shape[depth_axis]-1}  arrows move  p projection  t mode  s shadow  h/j/k/l pan  [ ] depth  a axes  3 return"
        stdscr.addstr(h-1, 0, status[:w-1])

        stdscr.refresh()

        key = stdscr.getch()
        if key == ord('3'):
            return display_axes, depth_axis, cr, cc, proj_on, proj_mode
        elif key == ord('p'):
            if not proj_on:
                proj_on = True
            else:
                proj_mode = (proj_mode + 1) % 4
        elif key == ord('s'):
            shadows_enabled = not shadows_enabled
        elif key == ord('t'):
            transparency_mode = (transparency_mode + 1) % 4
        elif key == ord('a'):
            display_axes, depth_axis = axis_picker(stdscr, tensor, display_axes, depth_axis)
        elif key == ord(']') and k < tensor.shape[depth_axis]-3:
            k += 1
        elif key == ord('[') and k > 0:
            k -= 1
        elif key == ord('h') and col_offset > 0:
            col_offset -= 1
        elif key == ord('l'):
            col_offset += 1
        elif key == ord('k') and row_offset > 0:
            row_offset -= 1
        elif key == ord('j'):
            row_offset += 1
        elif key == curses.KEY_UP:
            cr -= 1
        elif key == curses.KEY_DOWN:
            cr += 1
        elif key == curses.KEY_LEFT:
            cc -= 1
        elif key == curses.KEY_RIGHT:
            cc += 1


def slice_mode(stdscr, tensor, display_axes=[1,2], depth_axis=0):
    curses.curs_set(0)
    stdscr.keypad(True)

    k = 0
    cr, cc = 0, 0
    proj_on = False
    proj_mode = 0

    while True:
        stdscr.clear()
        h, w = stdscr.getmaxyx()

        idx = [0] * tensor.ndim
        idx[depth_axis] = k
        idx[display_axes[0]] = slice(None)
        idx[display_axes[1]] = slice(None)
        sl = tensor[tuple(idx)]

        sl_str = sl.astype(str)
        cell_w = max(len(x) for x in sl_str.flatten()) + 1

        if proj_on:
            usable_w = w - max(20, min(40, w//3))
        else:
            usable_w = w

        rows, cols = sl.shape
        needed_w = cols * cell_w
        needed_h = rows

        base_y = max(1, (h - needed_h) // 2)
        base_x = max(1, (usable_w - needed_w) // 2)

        cr = max(0, min(cr, rows - 1))
        cc = max(0, min(cc, cols - 1))

        for r in range(min(rows, h-3)):
            for c in range(min(cols, (usable_w-base_x)//cell_w)):
                s = sl_str[r, c].rjust(cell_w)
                attr = curses.A_REVERSE if (r == cr and c == cc) else curses.A_NORMAL
                stdscr.addstr(base_y + r, base_x + c*cell_w, s, attr)

        if proj_on and rows > 0 and cols > 0:
            front = sl
            idx1 = [0] * tensor.ndim
            idx1[depth_axis] = min(k+1, tensor.shape[depth_axis]-1)
            idx1[display_axes[0]] = slice(None)
            idx1[display_axes[1]] = slice(None)
            mid = tensor[tuple(idx1)]

            idx2 = [0] * tensor.ndim
            idx2[depth_axis] = min(k+2, tensor.shape[depth_axis]-1)
            idx2[display_axes[0]] = slice(None)
            idx2[display_axes[1]] = slice(None)
            back = tensor[tuple(idx2)]

            render_projection(stdscr, h, w, cr, cc, front, mid, back, proj_mode)

        status = f"[Slice] cursor=({cr},{cc}) projection={'on' if proj_on else 'off'} depth={k}/{tensor.shape[depth_axis]-1}  arrows move  p projection  [ ] depth  3 perspective  a axes  q quit"
        stdscr.addstr(h-1, 0, status[:w-1])
        stdscr.refresh()

        key = stdscr.getch()
        if key == ord('q'):
            break
        elif key == ord('3'):
            display_axes, depth_axis, cr, cc, proj_on, proj_mode = perspective_mode(stdscr, tensor, display_axes, depth_axis, cr, cc, proj_on, proj_mode)
        elif key == ord('p'):
            if not proj_on:
                proj_on = True
            else:
                proj_mode = (proj_mode + 1) % 4
        elif key == ord(']') and k < tensor.shape[depth_axis]-1:
            k += 1
        elif key == ord('[') and k > 0:
            k -= 1
        elif key == curses.KEY_UP:
            cr -= 1
        elif key == curses.KEY_DOWN:
            cr += 1
        elif key == curses.KEY_LEFT:
            cc -= 1
        elif key == curses.KEY_RIGHT:
            cc += 1
        elif key == ord('a'):
            display_axes, depth_axis = axis_picker(stdscr, tensor, display_axes, depth_axis)



def main(stdscr):
    np.random.seed(0)
    tensor = np.arange(12*20*40).reshape(12,20,40)
    slice_mode(stdscr, tensor, display_axes=[1,2], depth_axis=0)


def delver_tensor_viewer(obj, ctx=None):
    """
    Delver-compatible entry point for numeric tensors.

    Accepts:
        - numpy.ndarray
        - sequences convertible to ndarray
    """
    import curses
    import numpy as np

    # Normalize input to array
    try:
        arr = np.asarray(obj)
    except Exception:
        raise ValueError("Object cannot be converted to a numpy array")

    # Run the viewer
    curses.wrapper(lambda scr: slice_mode(scr, arr))

    return ctx


if __name__ == "__main__":
    curses.wrapper(main)

