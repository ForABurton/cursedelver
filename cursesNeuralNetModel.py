#!/usr/bin/env python3
import curses
import numpy as np
import inspect
import textwrap

_flops = {}

def flops_hook(module, inp, out):
    """Compute FLOPs for a single forward pass of a module."""
    flops = 0
    # Convert input/output to shapes
    in_shape = inp[0].shape if isinstance(inp, (tuple,list)) else inp.shape
    out_shape = out.shape

    # Linear
    if isinstance(module, torch.nn.Linear):
        flops = 2 * np.prod(in_shape)  # in_features*batch already included
    # Conv2d
    elif isinstance(module, torch.nn.Conv2d):
        b, c_out, h_out, w_out = out_shape
        c_in = module.in_channels
        kh, kw = module.kernel_size
        groups = module.groups
        flops = 2 * b * c_out * h_out * w_out * (c_in//groups) * kh * kw
    # Multihead attention (approx)
    elif isinstance(module, torch.nn.MultiheadAttention):
        seq_len, embed_dim = out_shape[-2], out_shape[-1]
        flops = 4 * seq_len**2 * embed_dim
    # LayerNorm / BatchNorm
    elif isinstance(module, (torch.nn.LayerNorm, torch.nn.BatchNorm2d)):
        flops = 2 * np.prod(out_shape)
    # Activation
    elif isinstance(module, (torch.nn.ReLU, torch.nn.GELU, torch.nn.Sigmoid)):
        flops = np.prod(out_shape)
    else:
        # fallback
        flops = 2 * sum(p.numel() for p in module.parameters())

    _flops[module] = flops

def attach_flops_hooks(model):
    hooks = []
    for m in model.modules():
        if len(list(m.children())) == 0:  # leaf modules only
            hooks.append(m.register_forward_hook(flops_hook))
    return hooks

def compute_model_flops(model, input_sample):
    global _flops
    _flops = {}
    hooks = attach_flops_hooks(model)
    with torch.no_grad():
        model(input_sample)
    for h in hooks:
        h.remove()
    total_flops = sum(_flops.values())
    return total_flops, _flops

def run_dummy_forward(node, batch_size=1):
    """
    Recursively run a dummy forward pass through this node's module
    and store shapes for leaf nodes.
    """
    import torch

    if node.obj is None:
        return

    # Create dummy input if shape known; otherwise guess
    shape = node.shape_in or (batch_size, 1, 28, 28)  # fallback default
    dummy_input = torch.randn(*shape)

    # Attach temporary hook to record input/output shapes
    def shape_hook(m, inp, out):
        node.shape_in = inp[0].shape if isinstance(inp, (tuple, list)) else inp.shape
        node.shape_out = out.shape
        node.status["activated"] = True  # mark status

    h = node.obj.register_forward_hook(shape_hook)
    with torch.no_grad():
        node.obj(dummy_input)
    h.remove()

def record_shapes_hook(module, inp, out):
    if hasattr(module, 'input_shape') == False:
        module.input_shape = inp[0].shape if isinstance(inp, (tuple,list)) else inp.shape
    if hasattr(module, 'output_shape') == False:
        module.output_shape = out.shape


def _is_attention(node):
    n = node.type_name.lower()
    return ("attention" in n or
            "multihead" in n or
            "selfattn" in n or
            "attn" in n)

def _is_mlp(node):
    # Catch feed-forward blocks, dense stacks, GELU MLPs
    n = node.type_name.lower()
    return ("dense" in n or
            "linear" in n or
            "mlp" in n or
            "feedforward" in n or
            "ffn" in n or
            "ff" == n)

def _is_layernorm(node):
    return "layernorm" in node.type_name.lower() or "layer_norm" in node.type_name.lower()

def _merge_single_pathChains(node):
    """Flattens degenerate chains where each node has only 1 child."""
    while len(node.children) == 1 and not node.obj:
        node = node.children[0]
    return node


###########################################################################
# MODEL NODE (shared representation)
###########################################################################

class ModelNode:
    __slots__ = ("name","type_name","param_count","shape_in","shape_out","children","parent","obj")

    def __init__(self, name, type_name, param_count, shape_in=None, shape_out=None, children=None, obj=None):
        self.name = name
        self.type_name = type_name
        self.param_count = param_count
        self.shape_in = shape_in
        self.shape_out = shape_out
        self.children = children or []
        for c in self.children:
            c.parent = self
        self.parent = None
        self.obj = obj


###########################################################################
# EXTRACTORS
###########################################################################

def extract_torch_model(model):
    import torch.nn as nn

    def walk(mod, prefix=""):
        children = []
        for name, child in mod.named_children():
            pname = f"{prefix}.{name}" if prefix else name
            children.append(walk(child, pname))

        param_count = sum(p.numel() for p in mod.parameters(recurse=False))

        # Try to find shapes if possible
        s_in = getattr(mod, 'input_shape', None)
        s_out = getattr(mod, 'output_shape', None)

        return ModelNode(
            name=prefix or mod.__class__.__name__,
            type_name=mod.__class__.__name__,
            param_count=param_count,
            shape_in=s_in,
            shape_out=s_out,
            children=children,
            obj=mod
        )

    return walk(model)


def extract_keras_model(model):
    def walk(layer):
        # Keras layers store sublayers in _layers or children attribute depending on TF version
        kids = []
        for sub in getattr(layer, "_layers", []):
            kids.append(walk(sub))

        return ModelNode(
            name=layer.name,
            type_name=layer.__class__.__name__,
            param_count=layer.count_params(),
            shape_in=getattr(layer, "input_shape", None),
            shape_out=getattr(layer, "output_shape", None),
            children=kids,
            obj=layer
        )

    return walk(model)


def extract_hf_model(model):
    # HuggingFace uses Torch or Keras under the hood
    try:
        import torch.nn as nn
        if isinstance(model, nn.Module):
            return extract_torch_model(model)
    except:
        pass
    try:
        import tensorflow as tf
        if isinstance(model, tf.keras.Model):
            return extract_keras_model(model)
    except:
        pass
    raise TypeError("Unsupported HuggingFace model base class.")


###########################################################################
# ACTIVATION + GRADIENT CAPTURE (Torch only)
###########################################################################

_last_activation = None
_last_gradient = None
_active_hooks = []

def attach_activation_hooks(module):
    """Install forward + backward hooks on a given torch.nn.Module."""
    global _last_activation, _last_gradient, _active_hooks
    import torch

_last_activation = None
_last_gradient = None
_active_hooks = []

def attach_activation_hooks(module):
    """Install forward + backward hooks on a given torch.nn.Module."""
    global _last_activation, _last_gradient, _active_hooks
    import torch

    _last_activation = None
    _last_gradient = None

    def fwd_hook(m, inp, out):
        global _last_activation
        try:
            _last_activation = out.detach().cpu().numpy()
        except:
            _last_activation = None

    def bwd_hook(m, grad_in, grad_out):
        global _last_gradient
        try:
            _last_gradient = grad_out[0].detach().cpu().numpy()
        except:
            _last_gradient = None

    # Remove old hooks
    for h in _active_hooks:
        try: h.remove()
        except: pass
    _active_hooks = []

    _active_hooks.append(module.register_forward_hook(fwd_hook))
    _active_hooks.append(module.register_full_backward_hook(bwd_hook))


    def get_activation():
        return _last_activation


    def get_gradient():
        return _last_gradient

###########################################################################
# VIEWER OUTPUT ROUTING (replace these later)
###########################################################################

def open_tensor(arr):
    """Placeholder: Replace with your tensor viewer."""
    print("[open_tensor] shape:", arr.shape)
    input("Press Enter to return...")


def open_dataframe(arr):
    """Placeholder: Replace with your 2D viewer."""
    print("[open_dataframe]")
    print(arr)
    input("Press Enter to return...")


def open_graph(mat):
    """Placeholder: Replace with your adjacency/attention viewer."""
    print("[open_graph] matrix shape:", mat.shape)
    input("Press Enter to return...")


###########################################################################
# RENDER HELPERS
###########################################################################

def format_shape(s):
    if s is None:
        return "?"
    try:
        return "×".join(str(x) for x in s)
    except:
        return str(s)


def flatten_tree(root):
    out = []
    def walk(n, depth=0):
        out.append((n, depth))
        for c in n.children:
            walk(c, depth+1)
    walk(root, 0)
    return out


###########################################################################
# CURSES UI
###########################################################################

def view_model_tree(stdscr, root):
    curses.curs_set(0)
    flat = flatten_tree(root)
    idx = 0
    scroll = 0

    while True:
        stdscr.clear()
        h, w = stdscr.getmaxyx()

        # Draw list
        visible = flat[scroll:scroll+h-2]
        for i, (node, depth) in enumerate(visible):
            prefix = "  " * depth
            name = f"{prefix}{node.name} ({node.type_name}, {node.param_count} params)"
            if scroll + i == idx:
                stdscr.addnstr(i, 0, name, w-1, curses.A_REVERSE)
            else:
                stdscr.addnstr(i, 0, name, w-1)

        # Footer
        stdscr.addstr(
    h-1, 0,
    "↑↓ move  ENTER detail  a activ  g grad  h attn-graph  D diagram  q quit"
)

        stdscr.refresh()

        k = stdscr.getch()
        if k in (ord('q'), 27):
            break

        elif k == curses.KEY_UP:
            idx = max(0, idx-1)
        elif k == curses.KEY_DOWN:
            idx = min(len(flat)-1, idx+1)

        elif k in (10,13):  # detail view
            view_model_detail(stdscr, flat[idx][0])

        # capture / forward / display
        elif k == ord('a'):
            node,_ = flat[idx]
            if node.obj is not None:
                attach_activation_hooks(node.obj)
                act = get_activation()
                if act is not None:
                    if act.ndim >= 3:
                        curses.endwin(); open_tensor(act); curses.initscr()
                    else:
                        curses.endwin(); open_dataframe(act); curses.initscr()

        elif k == ord('g'):
            grad = get_gradient()
            if grad is not None:
                if grad.ndim >= 3:
                    curses.endwin(); open_tensor(grad); curses.initscr()
                else:
                    curses.endwin(); open_dataframe(grad); curses.initscr()

        elif k == ord('h'):
            act = get_activation()
            if act is not None and act.ndim == 4:
                # assume [batch, heads, query, key]
                m = act.mean(axis=0)  # simplify
                curses.endwin(); open_graph(m); curses.initscr()

        elif k == ord('D'):   # Diagram view
            curses.endwin()
            curses.wrapper(render_diagram, root)

        # scroll adjust
        if idx < scroll:
            scroll = idx
        elif idx > scroll + (h-3):
            scroll = idx - (h-3)


def view_model_detail(stdscr, node):
    curses.curs_set(0)
    while True:
        stdscr.clear()
        h,w = stdscr.getmaxyx()

        lines = [
            f"Name:     {node.name}",
            f"Type:     {node.type_name}",
            f"Params:   {node.param_count:,}",
            f"Input:    {format_shape(node.shape_in)}",
            f"Output:   {format_shape(node.shape_out)}",
            "",
        ]

        # Try to show source
        try:
            src = inspect.getsource(node.obj)
            src = textwrap.dedent(src).splitlines()
            lines.append("Source:")
            lines.extend(src)
        except:
            pass

        for i, ln in enumerate(lines[:h-2]):
            stdscr.addnstr(i,0,ln,w-1)

        stdscr.addstr(
    h-1, 0,
    "u back  e edit  m modelargs p params f FLOPs  D diff  a activ  g grad  h attn-graph L launch-dummy-pass  q quit"
)

        stdscr.refresh()

        k = stdscr.getch()
        if k in (ord('q'),27,ord('u')):
            return

        elif k == ord('a'):
            attach_activation_hooks(node.obj)
            act = get_activation()
            if act is not None:
                curses.endwin()
                if act.ndim >= 3:
                    open_tensor(act)
                else:
                    open_dataframe(act)
                curses.initscr()

        elif k == ord('g'):
            grad = get_gradient()
            if grad is not None:
                curses.endwin()
                if grad.ndim >= 3:
                    open_tensor(grad)
                else:
                    open_dataframe(grad)
                curses.initscr()

        elif k == ord('h'):
            act = get_activation()
            if act is not None and act.ndim == 4:
                curses.endwin()
                open_graph(act.mean(axis=0))
                curses.initscr()

        elif k == ord('e'):
            edit_layer_source(node.obj)

        elif k == ord('m'):
            edit_layer_params(stdscr, node)

        elif k == ord('D'):
            try:
                src = inspect.getsource(node.obj.__class__)
                src_new = textwrap.dedent(src)
                curses.endwin()
                show_diff(stdscr, src, src_new)
                curses.initscr()
            except Exception:
                pass

        elif k == ord('p'):  # 'p' for parameters
            node, _ = flat[idx]
            if node.obj is not None:
                import torch
                import numpy as np

                # Gather all named parameters
                params = list(node.obj.named_parameters())
                if not params:
                    curses.endwin()
                    print(f"{node.name} has no parameters.")
                    input("Press Enter...")
                    curses.initscr()
                    continue

                for name, tensor in params:
                    arr = tensor.detach().cpu().numpy()
                    curses.endwin()
                    print(f"Parameter: {name}, shape: {arr.shape}")
                    if arr.ndim >= 2:
                        open_tensor(arr)       # uses your existing viewer
                    else:
                        open_dataframe(arr)    # fallback for 1D
                    curses.initscr()

        elif k == ord('f'):
            import torch
            if node.obj is not None:
                # Prepare a dummy input based on input shape
                shape = node.shape_in
                if shape is None:
                    stdscr.addstr(h-2, 0, "No input shape available for FLOPs calculation")
                    stdscr.getch()
                    continue

                # Convert shape to torch tensor
                try:
                    dummy_input = torch.randn(*shape)
                except Exception as e:
                    stdscr.addstr(h-2, 0, f"Failed to create input: {e}")
                    stdscr.getch()
                    continue

                total_flops, flops_dict = compute_model_flops(node.obj, dummy_input)
                curses.endwin()
                print(f"FLOPs for {node.name} ({node.type_name}): {total_flops:,}")
                input("Press Enter to continue...")
                curses.initscr()
        elif k == ord('L'):
            node, _ = flat[idx]
            run_dummy_forward(node)

###########################################################################
# PUBLIC ENTRY
###########################################################################

def view_model(model):
    """Main entry point: auto-detect framework + launch UI."""
    try:
        import torch.nn as nn
        if isinstance(model, nn.Module):
            root = extract_torch_model(model)
            curses.wrapper(view_model_tree, root)
            return
    except:
        pass

    try:
        import tensorflow as tf
        if isinstance(model, tf.keras.Model):
            root = extract_keras_model(model)
            curses.wrapper(view_model_tree, root)
            return
    except:
        pass

    # HuggingFace fallback
    try:
        root = extract_hf_model(model)
        curses.wrapper(view_model_tree, root)
        return
    except:
        pass

    raise TypeError("Unsupported model type.")

def group_transformer_blocks(root):
    """
    Returns a new tree where transformer layers are grouped into blocks.
    Operates recursively and non-destructively.
    """

    # Recursively group children first
    new_children = [group_transformer_blocks(ch) for ch in root.children]

    # If this node is not a transformer parent, return as-is
    name_lower = root.name.lower()
    type_lower = root.type_name.lower()

    # Detect common transformer container nodes
    if any(k in type_lower for k in ("encoder", "decoder", "transformer", "bert", "gpt", "llama", "t5", "xformer", "blocklist", "layerlist")):
        # We will look for repeating Attention + MLP patterns.
        blocks = []
        current_block = []
        stage = None   # "attn" or "mlp" typically

        for ch in new_children:
            ch_s = _merge_single_pathChains(ch)

            if _is_attention(ch_s):
                # If starting or switching block, commit previous
                if stage == "mlp" and current_block:
                    blocks.append(current_block)
                    current_block = []
                stage = "attn"
                current_block.append(ch_s)

            elif _is_mlp(ch_s):
                if stage == "attn" and current_block:
                    current_block.append(ch_s)
                    blocks.append(current_block)
                    current_block = []
                    stage = None
                else:
                    current_block.append(ch_s)
                    stage = "mlp"

            else:
                # Commit current block if any
                if current_block:
                    blocks.append(current_block)
                    current_block = []
                    stage = None
                blocks.append([ch_s])

        # Commit final block
        if current_block:
            blocks.append(current_block)

        # Rebuild grouped structure
        grouped_nodes = []
        for i, blk in enumerate(blocks):
            if len(blk) == 1 and blk[0].type_name.lower() not in ("linear","dense"):
                grouped_nodes.append(blk[0])
                continue

            bname = f"Block_{i}"
            bnode = ModelNode(
                name=bname,
                type_name="TransformerBlock",
                param_count=sum(ch.param_count for ch in blk if hasattr(ch, "param_count")),
                shape_in=blk[0].shape_in,
                shape_out=blk[-1].shape_out,
                children=blk,
                obj=None,
            )
            for ch in blk:
                ch.parent = bnode
            grouped_nodes.append(bnode)

        root.children = grouped_nodes
        return root

    # Not a transformer container -- return with grouped children
    root.children = new_children
    return root


#####################################################################
# MODEL DIAGRAM LAYOUT
#####################################################################

def _assign_layers(root):
    """Assign vertical layers based on distance from root."""
    from collections import deque
    layer = {root: 0}
    q = deque([root])
    while q:
        n = q.popleft()
        for ch in n.children:
            if ch not in layer:
                layer[ch] = layer[n] + 1
                q.append(ch)
    return layer

def _order_within_layers(nodes_by_layer):
    """Simple median-based ordering to reduce crossings."""
    # We do 2 sweeps: downward then upward
    for _ in range(2):
        for layer in sorted(nodes_by_layer.keys()):
            layer_nodes = nodes_by_layer[layer]
            # If a node has parents, use median parent position to sort
            scored = []
            for n in layer_nodes:
                parents = [p for p in nodes_by_layer.get(layer-1, []) if n in p.children]
                if parents:
                    avg = sum(parents.index(p) for p in parents if p in layer_nodes) / len(parents)
                else:
                    avg = layer_nodes.index(n)
                scored.append((avg, n))
            scored.sort(key=lambda x: x[0])
            nodes_by_layer[layer] = [n for _,n in scored]
    return nodes_by_layer

def layout_model(root):
    """Return dict: node -> (x,y) positions for diagram mode."""
    layer = _assign_layers(root)
    nodes_by_layer = {}
    for n,l in layer.items():
        nodes_by_layer.setdefault(l, []).append(n)

    nodes_by_layer = _order_within_layers(nodes_by_layer)

    # Spacing
    dx = 14   # width spacing
    dy = 4    # vertical spacing

    pos = {}
    for l, nodes in nodes_by_layer.items():
        for i, n in enumerate(nodes):
            pos[n] = (i * dx, l * dy)
    return pos

#####################################################################
# DIAGRAM VIEWER (ASCII PAN + ZOOM)
#####################################################################

def render_diagram(stdscr, root):
    import curses
    curses.curs_set(0)

    pos = layout_model(root)
    ox = 0   # camera offset X
    oy = 0   # camera offset Y
    zoom = 1 # integer zoom scale (1,2,...)

    # Precompute edges
    edges = []
    for n in pos:
        for ch in n.children:
            edges.append((n, ch))

    while True:
        stdscr.clear()
        h, w = stdscr.getmaxyx()

        # Draw nodes
        for n,(x,y) in pos.items():
            sx = int((x - ox) * zoom)
            sy = int((y - oy) * zoom)
            if 0 <= sy < h-1 and 0 <= sx < w-1:
                label = n.name if n.name else n.type_name
                stdscr.addnstr(sy, sx, label[:12], w-sx-1)

        # Draw edges (simple ASCII arcs)
        for a,b in edges:
            (x1,y1) = pos[a]
            (x2,y2) = pos[b]
            x1 = int((x1 - ox) * zoom)
            y1 = int((y1 - oy) * zoom)
            x2 = int((x2 - ox) * zoom)
            y2 = int((y2 - oy) * zoom)
            if y1 == y2:
                # horizontal arrow
                step = 1 if x2>x1 else -1
                for x in range(x1, x2, step):
                    if 0<=y1<h-1 and 0<=x<w-1:
                        stdscr.addch(y1, x, '-')
            else:
                # simple slanted edge
                steps = max(abs(x2-x1), abs(y2-y1))
                for i in range(steps+1):
                    tx = x1 + (x2-x1)*i//steps
                    ty = y1 + (y2-y1)*i//steps
                    if 0<=ty<h-1 and 0<=tx<w-1:
                        stdscr.addch(ty, tx, '.')

        stdscr.addstr(
    h-1, 0,
    "←→↑↓ pan   +/- zoom   g export graphviz   t export tikz   q quit"
)

        stdscr.refresh()

        k = stdscr.getch()
        if k == ord('q'):
            break
        elif k == curses.KEY_LEFT:
            ox -= 3
        elif k == curses.KEY_RIGHT:
            ox += 3
        elif k == curses.KEY_UP:
            oy -= 2
        elif k == curses.KEY_DOWN:
            oy += 2
        elif k == ord('+'):
            zoom = max(1, zoom+1)
        elif k == ord('-'):
            zoom = max(1, zoom-1)
        elif k == ord('g'):
            export_graphviz(root)
        elif k == ord('t'):
            export_tikz(root)

#####################################################################
# GRAPHVIZ EXPORT
#####################################################################

def export_graphviz(root, filename="model_graph.dot"):
    pos = layout_model(root)
    with open(filename,"w") as f:
        f.write("digraph Model {\n  rankdir=TB;\n")
        for n,(x,y) in pos.items():
            lbl = n.name if n.name else n.type_name
            f.write(f'  "{id(n)}" [label="{lbl}"];\n')
        for n in pos:
            for ch in n.children:
                f.write(f'  "{id(n)}" -> "{id(ch)}";\n')
        f.write("}\n")
    print(f"Exported Graphviz to {filename}")


import tempfile, subprocess, os, sys, ast, difflib

def edit_layer_source(layer_obj):
    """Open the source of a layer/class/function in $EDITOR, hot-reload when saved."""
    try:
        src = inspect.getsource(layer_obj.__class__)
    except Exception:
        print("No editable source found for", layer_obj)
        input("Press Enter...")
        return False

    src = textwrap.dedent(src)
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as f:
        fname = f.name
        f.write(src)

    curses.endwin()
    subprocess.call([os.getenv("EDITOR", "nano"), fname])

    with open(fname, "r") as f:
        new_src = f.read()
    os.remove(fname)

    # compile + exec replacement
    try:
        module = sys.modules[layer_obj.__class__.__module__]
        old_src = src.splitlines()
        new_ast = ast.parse(new_src)
        code = compile(new_ast, fname, "exec")
        ns = module.__dict__.copy()
        exec(code, ns)
        new_cls = ns.get(layer_obj.__class__.__name__, None)
        if new_cls:
            layer_obj.__class__ = new_cls
            print("Replaced class in memory.")
        else:
            print("Edit saved but no matching class found.")
    except Exception as e:
        print("Edit failed:", e)
    input("Press Enter to continue...")
    curses.initscr()
    return True

def edit_layer_params(stdscr, node):
    """Prompt user to edit numeric or string parameters interactively."""
    obj = node.obj
    if obj is None:
        return
    attrs = [(k, getattr(obj, k)) for k in dir(obj)
              if not k.startswith("_") and isinstance(getattr(obj, k), (int, float, str))]

    idx = 0
    while True:
        stdscr.clear()
        h, w = stdscr.getmaxyx()
        for i, (k, v) in enumerate(attrs):
            line = f"{k} = {v}"
            if i == idx:
                stdscr.addnstr(i, 0, line, w-1, curses.A_REVERSE)
            else:
                stdscr.addnstr(i, 0, line, w-1)
        stdscr.addstr(h-1, 0, "↑↓ select  ENTER edit  q quit")
        stdscr.refresh()
        k = stdscr.getch()
        if k in (ord('q'), 27):
            break
        elif k == curses.KEY_UP:
            idx = max(0, idx-1)
        elif k == curses.KEY_DOWN:
            idx = min(len(attrs)-1, idx+1)
        elif k in (10,13):
            key, val = attrs[idx]
            curses.echo()
            stdscr.addstr(h-2, 0, f"New value for {key}: ")
            newv = stdscr.getstr(h-2, len(f"New value for {key}: ")).decode()
            curses.noecho()
            try:
                # simple cast inference
                if isinstance(val, int): newv = int(newv)
                elif isinstance(val, float): newv = float(newv)
                setattr(obj, key, newv)
                attrs[idx] = (key, newv)
            except Exception as e:
                stdscr.addstr(h-3, 0, f"Error: {e}")
                stdscr.getch()

def show_diff(stdscr, old_text, new_text):
    diff = difflib.unified_diff(
        old_text.splitlines(), new_text.splitlines(),
        fromfile="old", tofile="new", lineterm=""
    )
    lines = list(diff)
    h, w = stdscr.getmaxyx()
    for i, ln in enumerate(lines[:h-2]):
        stdscr.addnstr(i, 0, ln[:w-1])
    stdscr.addstr(h-1, 0, "Press any key to return...")
    stdscr.getch()

    stdscr.addstr(h-1,0,"u back  e edit  m params  D diff  a activ  g grad  h attn-graph  q quit")

#elif k == ord('e'):
#    edit_layer_source(node.obj)
#elif k == ord('m'):
#    edit_layer_params(stdscr, node)
#elif k == ord('D'):
#    try:
#        src = inspect.getsource(node.obj.__class__)
#        src_new = textwrap.dedent(src)
#        curses.endwin()
#        show_diff(stdscr, src, src_new)
#    except Exception:
#        pass

###########################################################################
# FUTURE: Live activation streaming subsystem
###########################################################################
# class LiveActivationMonitor:
#     """Planned subsystem for real-time streaming of activations/gradients."""
#     def __init__(self, model):
#         self.model = model
#         self.queue = None
#     def start(self): ...
#     def stop(self): ...
#     def update_view(self): ...
# The current viewer already provides hooks (a/g keys) that can
# later be redirected to consume streamed tensors instead of static ones.


#####################################################################
# TIKZ EXPORT
#####################################################################

def export_tikz(root, filename="model_graph.tex"):
    pos = layout_model(root)
    with open(filename, "w") as f:
        f.write("\\begin{tikzpicture}[node distance=2cm,>=stealth]\n")
        # nodes
        for n,(x,y) in pos.items():
            lbl = n.name if n.name else n.type_name
            f.write(f'  \\node (N{id(n)}) at ({x/4},{-y/4}) {{{lbl}}};\n')
        # edges
        for n in pos:
            for ch in n.children:
                f.write(f'  \\draw[->] (N{id(n)}) -- (N{id(ch)});\n')
        f.write("\\end{tikzpicture}\n")
    print(f"Exported TikZ to {filename}")

#elif key == ord('D'):   # Diagram view
#    curses.endwin()
#    curses.wrapper(render_diagram, root)

def delver_neural_model_viewer(model, ctx=None):
    view_model(model)
    return ctx


if __name__ == "__main__":
    print("Import this module and call: view_model(model)")


