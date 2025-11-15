#!/usr/bin/env python3
import curses
import math
import time
from dataclasses import dataclass
from typing import List, Optional

# ------------------------------------------
# Graph Model
# ------------------------------------------
@dataclass
class Edge:
    kind: str              # "simple" | "directed" | "multi" | "hyper"
    nodes: List[str]       # list of node names
    label: Optional[str] = None
    weight: float = 1.0

NODE_W = 7
NODE_H = 3



class Node:
    def __init__(self, name):
        self.name = name
        self.x = 0.0
        self.y = 0.0
        self.vx = 0.0
        self.vy = 0.0
        self.w = NODE_W
        self.h = NODE_H
        self.frozen = False
        self.meta = {}       # <-- arbitrary key/value metadata


# Example graph
EDGES = [
    Edge("simple",   ["A","B"]),
    Edge("directed", ["B","C"]),
    Edge("multi",    ["B","C"]),
    Edge("hyper",    ["A","C","D"]),
    Edge("simple",   ["C","E"]),
]

import json

def load_from_d3(data):
    """
    Load from D3 force-graph JSON format:
      {
        "nodes": [{"id": "A"}, {"id": "B"}, ...],
        "links": [{"source": "A", "target": "B", "type": "simple"}, ...]
      }
    """
    nodes = {n["id"]: Node(n["id"]) for n in data["nodes"]}
    edges = []
    for link in data["links"]:
        kind = link.get("type", "simple")  # default if unspecified
        a = link["source"]
        b = link["target"]
        if isinstance(a, dict): a = a["id"]
        if isinstance(b, dict): b = b["id"]
        edges.append(Edge(kind, [a,b]))
    return nodes, edges


def load_from_networkx(G):
    """
    Load from a networkx Graph, DiGraph, MultiGraph, MultiDiGraph.
    """
    nodes = {n: Node(n) for n in G.nodes()}
    edges = []

    # Multi-edge aware
    if G.is_multigraph():
        for u, v, key, data in G.edges(keys=True, data=True):
            kind = data.get("kind", "multi")
            if isinstance(u, tuple): u = u[0]
            if isinstance(v, tuple): v = v[0]
            edges.append(Edge(kind, [u,v]))
    else:
        for u, v, data in G.edges(data=True):
            kind = data.get("kind", "directed" if G.is_directed() else "simple")
            edges.append(Edge(kind, [u,v]))

    return nodes, edges


# ------------------------------------------
# Drawing + UI
# ------------------------------------------
def draw_box(stdscr, node, cx, cy, highlight=False):
    x0 = int(node.x - node.w//2 - cx)
    y0 = int(node.y - node.h//2 - cy)
    attr = curses.A_REVERSE if highlight else curses.A_NORMAL

    for dy in range(node.h):
        for dx in range(node.w):
            y = y0 + dy
            x = x0 + dx
            if dy in (0,node.h-1):
                ch = "-" if dx not in (0,node.w-1) else "+"
            else:
                ch = " " if dx not in (0,node.w-1) else "|"
            try: stdscr.addch(y, x, ch, attr)
            except: pass

    label = node.name
    lx = int(node.x - cx - len(label)//2)
    ly = int(node.y - cy)
    try: stdscr.addstr(ly, lx, label, attr)
    except: pass


def bresenham_points(x0, y0, x1, y1):
    pts=[]
    dx=abs(x1-x0); dy=abs(y1-y0)
    sx=1 if x0<x1 else -1
    sy=1 if y0<y1 else -1
    err=dx-dy
    while True:
        pts.append((x0,y0))
        if x0==x1 and y0==y1: break
        e2=err*2
        if e2>-dy: err-=dy; x0+=sx
        if e2< dx: err+=dx; y0+=sy
    return pts


def draw_directed_line(stdscr, x0,y0, x1,y1, cx,cy):
    pts = bresenham_points(int(x0-cx), int(y0-cy), int(x1-cx), int(y1-cy))
    if not pts: return
    for px,py in pts[:-1]:
        try: stdscr.addch(py, px, ".")
        except: pass
    ax, ay = pts[-1]
    try: stdscr.addch(ay, ax, ">")
    except: pass


def draw_undirected_line(stdscr, x0,y0, x1,y1, cx,cy):
    for px,py in bresenham_points(int(x0-cx), int(y0-cy), int(x1-cx), int(y1-cy)):
        try: stdscr.addch(py, px, ".")
        except: pass


def draw_multi_line(stdscr, x0,y0, x1,y1, cx,cy, offset_index):
    dx=x1-x0; dy=y1-y0
    dist=max(math.hypot(dx,dy),1e-6)
    ox=-dy/dist; oy=dx/dist
    shift=(offset_index)*1.5
    x0+=ox*shift; y0+=oy*shift
    x1+=ox*shift; y1+=oy*shift
    draw_undirected_line(stdscr,x0,y0,x1,y1,cx,cy)


def draw_hyper_edges(stdscr, nodes, edges, cx, cy):
    for e in edges:
        if e.kind!="hyper": continue
        pts=[nodes[n] for n in e.nodes]
        cxn=sum(p.x for p in pts)/len(pts)
        cyn=sum(p.y for p in pts)/len(pts)
        for p in pts:
            draw_undirected_line(stdscr,p.x,p.y,cxn,cyn,cx,cy)


def draw_node_inspector(stdscr, selected, edges, h, w):
    panel_w = 28
    x0 = w - panel_w
    y = 1

    for i in range(h):
        try: stdscr.addch(i, x0-1, "|")
        except: pass

    def put(s):
        nonlocal y
        if y < h-1:
            stdscr.addstr(y, x0, s[:panel_w-1])
            y += 1

    put("[ Node Inspector ]")
    put("")
    put(f"Name:   {selected.name}")
    put(f"Frozen: {selected.frozen}")
    put(f"Pos: ({int(selected.x)}, {int(selected.y)})")
    put(f"Vel: ({selected.vx:.2f},{selected.vy:.2f})")
    put("")
    put("Meta:")
    if selected.meta:
        for k,v in selected.meta.items():
            put(f" {k}: {v}")
    else:
        put(" (none)")
    put("")
    put("Edges:")
    for e in edges:
        if selected.name in e.nodes:
            if e.kind=="hyper":
                put(" hyper: " + ",".join(e.nodes))
            else:
                put(f" {e.kind}: {e.nodes}")


def get_input(stdscr, prompt):
    curses.echo()
    stdscr.nodelay(False)
    h,w=stdscr.getmaxyx()
    stdscr.addstr(h-2,0," "*(w-1))
    stdscr.addstr(h-2,0,prompt)
    stdscr.refresh()
    s = stdscr.getstr(h-2,len(prompt),60).decode("utf-8").strip()
    stdscr.nodelay(True)
    curses.noecho()
    return s


# ------------------------------------------
# Force Layout
# ------------------------------------------
def force_layout(nodes, edges, dt=0.1):
    repulsion=1500; attraction=0.04; hyper_attraction=0.03; damping=0.9
    ns=list(nodes.values())

    for i in range(len(ns)):
        a=ns[i]
        if a.frozen: continue
        for j in range(i+1,len(ns)):
            b=ns[j]
            dx=a.x-b.x; dy=a.y-b.y
            dist=math.hypot(dx,dy)+1e-6
            f=repulsion/(dist*dist)
            ux,uy=dx/dist,dy/dist
            a.vx+=ux*f*dt; a.vy+=uy*f*dt
            if not b.frozen:
                b.vx-=ux*f*dt; b.vy-=uy*f*dt

    multi_count={}
    for e in edges:
        if e.kind!="hyper" and len(e.nodes)==2:
            a,b=nodes[e.nodes[0]],nodes[e.nodes[1]]
            dx=b.x-a.x; dy=b.y-a.y
            dist=math.hypot(dx,dy)+1e-6
            f=attraction*dist*e.weight
            ux,uy=dx/dist,dy/dist
            if not a.frozen:
                a.vx+=ux*f*dt; a.vy+=uy*f*dt
            if not b.frozen:
                b.vx-=ux*f*dt; b.vy-=uy*f*dt
        elif e.kind=="hyper":
            pts=[nodes[n] for n in e.nodes]
            cxn=sum(p.x for p in pts)/len(pts)
            cyn=sum(p.y for p in pts)/len(pts)
            for p in pts:
                if p.frozen: continue
                dx=cxn-p.x; dy=cyn-p.y
                p.vx+=dx*hyper_attraction*dt
                p.vy+=dy*hyper_attraction*dt

    for n in nodes.values():
        if n.frozen: continue
        n.x+=n.vx*dt; n.y+=n.vy*dt
        n.vx*=damping; n.vy*=damping


# ------------------------------------------
# Main UI
# ------------------------------------------
def main(stdscr, nodes=None, edges=None):
    curses.curs_set(0)
    stdscr.nodelay(True)

    global EDGES

    # Accept loaded graphs, else fall back to default
    if nodes is not None and edges is not None:
        EDGES = edges
    else:
        node_set = {name for e in EDGES for name in e.nodes}
        nodes = {name: Node(name) for name in node_set}

    for name, n in list(nodes.items()):
        if isinstance(n, dict):
            fixed = Node(name)
            # preserve metadata if present
            fixed.meta.update(n)
            nodes[name] = fixed

    fixed_edges = []
    for e in edges:
        if isinstance(e, Edge):
            fixed_edges.append(e)
        elif isinstance(e, (tuple, list)) and len(e) == 2:
            fixed_edges.append(Edge("simple", [e[0], e[1]]))
        else:
            # ignore or skip malformed entries
            continue
    edges = fixed_edges
    EDGES = edges  # ensure global uses normalized list
        
    for i,n in enumerate(nodes.values()):
        n.x=i*(NODE_W+8)

    highlight=list(nodes.values())
    hi=0
    moving=False
    physics=True
    cx,cy=-20,-5

    while True:
        if physics: force_layout(nodes,EDGES)

        stdscr.clear()
        h,w=stdscr.getmaxyx()

        draw_hyper_edges(stdscr,nodes,EDGES,cx,cy)

        multi={}
        for e in EDGES:
            if len(e.nodes)==2:
                a,b=nodes[e.nodes[0]],nodes[e.nodes[1]]
                if e.kind=="simple":
                    draw_undirected_line(stdscr,a.x,a.y,b.x,b.y,cx,cy)
                elif e.kind=="directed":
                    draw_directed_line(stdscr,a.x,a.y,b.x,b.y,cx,cy)
                elif e.kind=="multi":
                    key=tuple(sorted(e.nodes))
                    idx=multi.get(key,0)
                    draw_multi_line(stdscr,a.x,a.y,b.x,b.y,cx,cy,idx)
                    multi[key]=idx+1

        current=highlight[hi]
        for n in nodes.values():
            draw_box(stdscr,n,cx,cy,highlight=(n is current))

        draw_node_inspector(stdscr,current,EDGES,h,w)

        msg="TAB select | ENTER move({}) | SPACE physics({}) | N add | E edge | X del node | D del edge | M meta | q quit".format(moving,physics)
        stdscr.addstr(h-1,0,msg[:w-1])
        stdscr.refresh()

        key=stdscr.getch()
        if key==-1:
            time.sleep(0.03); continue

        if key==ord('q'): break
        if key==ord(' '): physics=not physics
        if key==ord('\t'): hi=(hi+1)%len(highlight)

        if key in (10,13):
            moving=not moving
            current.frozen=moving
            continue

        if key==ord('n'):
            name=get_input(stdscr,"New node name: ")
            if name and name not in nodes:
                nodes[name]=Node(name)
                nodes[name].x=current.x+12
                nodes[name].y=current.y+4
                highlight.append(nodes[name])
            continue

        if key==ord('e'):
            kind=get_input(stdscr,"Edge type (simple/direct/multi/hyper): ").lower()
            if kind not in("simple","directed","multi","hyper"): continue
            if kind=="hyper":
                parts=get_input(stdscr,"Nodes (space-separated): ").split()
                if len(parts)>=2 and all(p in nodes for p in parts):
                    EDGES.append(Edge("hyper",parts))
                continue
            a=get_input(stdscr,"First node: ")
            b=get_input(stdscr,"Second node: ")
            if a in nodes and b in nodes and a!=b:
                EDGES.append(Edge(kind,[a,b]))
            continue

        if key==ord('x'):
            victim=current.name
            highlight.remove(current)
            del nodes[victim]
            EDGES[:]=[e for e in EDGES if victim not in e.nodes]
            hi%=len(highlight)
            current=highlight[hi]
            continue

        if key==ord('d'):
            a=get_input(stdscr,"Delete edge: first node: ")
            b=get_input(stdscr,"second node: ")
            EDGES[:]=[e for e in EDGES if set([a,b])!=set(e.nodes)]
            continue

        if key==ord('m'):
            k=get_input(stdscr,"Meta key: ")
            v=get_input(stdscr,"Meta value: ")
            if k:
                current.meta[k]=v
            continue

        if moving:
            if key==curses.KEY_UP: current.y-=1
            elif key==curses.KEY_DOWN: current.y+=1
            elif key==curses.KEY_LEFT: current.x-=2
            elif key==curses.KEY_RIGHT: current.x+=2
        else:
            if key==curses.KEY_UP: cy-=2
            elif key==curses.KEY_DOWN: cy+=2
            elif key==curses.KEY_LEFT: cx-=4
            elif key==curses.KEY_RIGHT: cx+=4

        time.sleep(0.03)
        
def delver_graph_viewer(obj, ctx=None):
    """
    Delver-compatible entry point.
    Accepts:
        - (nodes, edges)
        - D3-style JSON
        - networkx graphs
    """
    import curses
    #from cursesGraph import load_from_d3, load_from_networkx

    if isinstance(obj, tuple) and len(obj) == 2:
        nodes, edges = obj

    elif isinstance(obj, dict) and ("nodes" in obj and "links" in obj):
        nodes, edges = load_from_d3(obj)

    else:
        try:
            import networkx as nx
            if isinstance(obj, (nx.Graph, nx.DiGraph, nx.MultiGraph, nx.MultiDiGraph)):
                nodes, edges = load_from_networkx(obj)
            else:
                raise ValueError
        except Exception:
            raise ValueError("Unrecognized graph object for graph viewer.")

    curses.wrapper(lambda scr: main(scr, nodes=nodes, edges=edges))
    return ctx


if __name__=="__main__":
    curses.wrapper(main)

