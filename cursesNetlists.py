# cursesNetlist.py
# Not at all good at parsing or laying these out or inspecting/analyzing nontoy netlists yet...
# Maybe: nested circuits, parametric syntax, nontrivial netlists, electrical simulation xD
# The SPICE must flow!
from dataclasses import dataclass, field
from typing import Dict, List, Tuple, Optional


@dataclass
class NetNode:
    """Represents an electrical net (wire)."""
    name: str
    meta: Dict[str, str] = field(default_factory=dict)
    x: float = 0.0
    y: float = 0.0
    
@dataclass
class ComponentNode:
    name: str
    ctype: str
    ports: Dict[str, str]
    meta: Dict[str, str] = field(default_factory=dict)
    x: float = 0.0
    y: float = 0.0

    @property
    def type(self):
        return self.ctype


@dataclass
class GraphEdge:
    """
    Connects (component_name, port_name) -> net_name.
    Suitable for cursesGraph: treat component+port as edge endpoint.
    """
    comp: str
    port: str
    net: str
    meta: Dict[str, str] = field(default_factory=dict)


class NetlistSharedGraphModel:
    """
    A unified graph representation for SPICE + Verilog gate-level netlists.
    Parsers feed into this model, which can then be rendered by cursesGraph.
    """

    def __init__(self):
        self.components: Dict[str, ComponentNode] = {}
        self.nets: Dict[str, NetNode] = {}
        self.edges: List[GraphEdge] = []

    # ------------------------
    # Adders
    # ------------------------

    def add_net(self, name: str, **meta):
        if name not in self.nets:
            self.nets[name] = NetNode(name=name, meta=dict(meta))

    def add_component(self, name: str, ctype: str, ports: Dict[str, str], **meta):
        """
        ports = { "A": "n1", "B": "n2", "Y": "n3" }
        """
        self.components[name] = ComponentNode(name=name, ctype=ctype, ports=dict(ports), meta=dict(meta))

        # Ensure nets exist
        for net in ports.values():
            self.add_net(net)

        # Create edges
        for pin, net_name in ports.items():
            self.edges.append(GraphEdge(comp=name, port=pin, net=net_name))



    def get_component(self, name: str) -> Optional[ComponentNode]:
        return self.components.get(name)

    def get_net(self, name: str) -> Optional[NetNode]:
        return self.nets.get(name)

    def components_on_net(self, net_name: str) -> List[Tuple[str, str]]:
        """
        Returns list of (component_name, port_name) that touch this net.
        """
        return [(e.comp, e.port) for e in self.edges if e.net == net_name]

    def nets_of_component(self, comp_name: str) -> Dict[str, str]:
        """
        Returns port->net mapping for a component.
        """
        comp = self.get_component(comp_name)
        return comp.ports if comp else {}



    def to_curses_graph(self):
        """
        Produces node + edge structures that your existing cursesGraph can display.

        The mapping is:
            ComponentNode  -> rectangular node
            NetNode        -> smaller box or dot node
            GraphEdge      -> normal simple edge

        Return:
            nodes: Dict[str, Node]
            edges: List[Edge]
        """
        from cursesGraph import Node, Edge  # or adjust import path

        nodes = {}

        # Create component nodes
        for comp in self.components.values():
            n = Node(comp.name)
            n.meta["type"] = comp.ctype
            n.meta["ports"] = ", ".join(comp.ports.keys())
            for k, v in comp.meta.items():
                n.meta[k] = v
            nodes[comp.name] = n

        # Create net nodes
        for net in self.nets.values():
            name = f"NET:{net.name}"
            n = Node(name)
            n.meta["net"] = net.name
            for k, v in net.meta.items():
                n.meta[k] = v
            nodes[name] = n

        # Create edges
        edges = []
        for e in self.edges:
            a = e.comp
            b = f"NET:{e.net}"
            edges.append(Edge("simple", [a, b], label=e.port))

        return nodes, edges

import re

def parse_spice_file(text):
    """
    Minimal SPICE netlist parser.
    Returns a list of instance dicts:
        { "name", "type", "ports", "meta" }
    Does NOT simulate or interpret electrical parameters.
    """

    instances = []

    # Remove comments
    cleaned = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("*"):
            continue
        cleaned.append(line)

    # Simple tokenizer: split by whitespace and parenthesis
    token_split = re.compile(r"[()\s]+")

    subckt_stack = []   # support for subcircuits

    for line in cleaned:
        u = line.upper()

        # Subcircuit (we store name but do not create instances yet)
        if u.startswith(".SUBCKT"):
            parts = token_split.split(line)[1:]
            sub_name = parts[0]
            subckt_stack.append(sub_name)
            # We ignore subckt port definitions — optional extension
            continue

        if u.startswith(".ENDS"):
            if subckt_stack:
                subckt_stack.pop()
            continue

        # Simulation commands - skip
        if u.startswith("."):
            continue

        # Device line (instance)
        parts = token_split.split(line)
        if not parts:
            continue

        name = parts[0]

        # Device type identification based on initial letters
        # R, C, L, M, Q, D, X(subckt)
        dev_letter = name[0].upper()
        dtype = {
            "R": "RESISTOR",
            "C": "CAP",
            "L": "IND",
            "D": "DIODE",
            "Q": "BJT",
            "M": "MOS",
            "X": "SUBCKT",
        }.get(dev_letter, "DEVICE")

        # Ports = all tokens until we detect a parameter or model (heuristic)
        # Typical SPICE syntax: name node1 node2 node3 ... params...
        ports = []
        meta = {}

        for tok in parts[1:]:
            if "=" in tok:
                # param=value
                k, v = tok.split("=", 1)
                meta[k.lower()] = v
            elif tok.replace(".", "", 1).isdigit():
                # numeric literal, probably a value (ignored)
                meta.setdefault("value", tok)
            else:
                # net name or subckt name
                ports.append(tok)

        # If X device, last port is subckt name
        if dev_letter == "X" and len(ports) >= 2:
            meta["subckt"] = ports[-1]
            ports = ports[:-1]

        # Build port mapping: p1->N1, p2->N2, ...
        portmap = {}
        for i, p in enumerate(ports):
            pname = f"P{i+1}"
            portmap[pname] = p

        # Compose canonical instance record
        inst = {
            "name": name,
            "type": dtype,
            "ports": portmap,
            "meta": meta
        }

        instances.append(inst)

    return instances



#  simple tokenizer that handles parenthesis, dots, commas
token = re.compile(r"[\s(),;]+")

def parse_verilog_structural(text):
    """
    Minimal gate-level Verilog parser.
    Extracts only module INST ( .A(n1), .B(n2), .Y(n3) );
    Returns list of instances: {name, type, ports, meta}
    """

    instances = []

    cleaned = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("//"):
            continue
        cleaned.append(line)

    # Merge multiline instantiations
    lines = []
    buf = ""
    for ln in cleaned:
        buf += " " + ln
        if ";" in ln:
            lines.append(buf)
            buf = ""
    if buf.strip():
        lines.append(buf)

    for line in lines:
        # Ignore anything that looks like behavioral
        if any(word in line for word in ["assign", "always", "initial"]):
            continue

        # Expect format: TYPE INSTANCE ( .PORT(NET), ... );
        if "(" not in line or ")" not in line:
            continue

        # Pull out type + instance name
        header, ports_str = line.split("(", 1)
        ports_str = ports_str.rsplit(")", 1)[0]

        header_tokens = token.split(header.strip())
        if len(header_tokens) < 2:
            continue

        ctype = header_tokens[0]
        name = header_tokens[1]

        # Parse named-port list
        # Pattern: .A(n1), .B(n2), ...
        ports = {}
        entries = ports_str.split(".")
        for ent in entries:
            ent = ent.strip()
            if not ent:
                continue
            bits = token.split(ent)
            if len(bits) >= 2:
                pname = bits[0]
                net = bits[1]
                ports[pname] = net

        inst = {
            "name": name,
            "type": ctype,
            "ports": ports,
            "meta": {}
        }
        instances.append(inst)

    return instances


from collections import defaultdict, deque

def sugiyama_layout(nodes, edges, layer_gap=6, node_gap=10):
    """
    Compute a simple Sugiyama-style layered layout.
    nodes: dict of name->Node(has x,y)
    edges: list of Edge(kind, [a,b])
    """


    adj = defaultdict(list)
    indeg = defaultdict(int)

    for e in edges:
        if len(e.nodes) != 2:
            # Hyperedges not handled here; ignore
            continue
        a, b = e.nodes

        # Try to guess direction:
        #  If e.kind=="directed": a->b
        #  Otherwise choose lexicographically
        if e.kind == "directed":
            src, dst = a, b
        else:
            src, dst = (a, b) if a < b else (b, a)

        adj[src].append(dst)
        indeg[dst] += 1
        if src not in indeg:
            indeg[src] = indeg[src]  # ensure key exists

  
    # If cyclic, this still works by treating cycles as feeding same-layer or next-layer.
    layer = {n: 0 for n in nodes}

    # Kahn-like topological pass
    q = deque([n for n in nodes if indeg[n] == 0])
    visited = set(q)

    while q:
        u = q.popleft()
        for v in adj[u]:
            layer[v] = max(layer[v], layer[u] + 1)
            indeg[v] -= 1
            if indeg[v] == 0 and v not in visited:
                visited.add(v)
                q.append(v)

    # Remaining nodes (in cycles) get bumped forward
    for n in nodes:
        if n not in visited:
            layer[n] = layer[n] + 1

    # Group by layers
    buckets = defaultdict(list)
    for n, L in layer.items():
        buckets[L].append(n)

  
    for L, arr in buckets.items():
        arr.sort()  # stable readable ordering

   
    for L in sorted(buckets.keys()):
        arr = buckets[L]
        count = len(arr)

        # center horizontally around x=0
        W = (count - 1) * node_gap
        start_x = -W / 2

        for i, name in enumerate(arr):
            x = start_x + i * node_gap
            y = L * layer_gap
            nodes[name].x = x
            nodes[name].y = y

    return nodes
    

from collections import defaultdict, Counter

class CursesSafeNetlistComponentConsolidation:
    def __init__(self, graph):
        """
        graph must be a NetlistSharedGraphModel instance:
            graph.components[name] -> ComponentNode
            graph.nets[name] -> NetNode
        """
        self.graph = graph


    def consolidate(self):
        """
        Run all consolidation passes in a safe, ordered manner.
        """
        self._merge_bus_bits()
        self._collapse_buf_inv_chains()
        self._cluster_repeated_components()
        self._collapse_simple_passive_pairs()

        return self.graph

  
    def _merge_bus_bits(self):
        """
        Merge nets with names like:
            data[0], data[1], ... → data[]
        Only grouping; no semantic meaning inferred.
        """
        buckets = defaultdict(list)

        for net_name in list(self.graph.nets.keys()):
            # match foo[17] → base "foo[]"
            if "[" in net_name and net_name.endswith("]"):
                base = net_name.split("[",1)[0] + "[]"
                buckets[base].append(net_name)

        for base, members in buckets.items():
            if len(members) <= 1:
                continue

            # Create consolidated bus node
            if base not in self.graph.nets:
                self.graph.add_net(base)

            # Redirect any component-pin edges to the new bus node
            for comp in self.graph.components.values():
                for pin, net in list(comp.ports.items()):
                    if net in members:
                        comp.ports[pin] = base

            # Remove member nets
            for n in members:
                if n in self.graph.nets:
                    del self.graph.nets[n]

 
    def _collapse_buf_inv_chains(self):
        """
        Finds chains like:
             BUF1 → BUF2 → BUF3
        or   INV1 → INV2 → INV3
        and collapses them into:
             BUFx3   or   INVx3

        Very safe: only collapses identical cell types in a 1-in 1-out chain.
        """
        chain_candidates = []

        # Identify simple BUF/INV type components with exactly 1 input and 1 output
        for name, comp in self.graph.components.items():
            t = comp.type.lower()
            if t in ("buf", "buffer", "inv", "inverter"):
                if len(comp.ports) == 2:
                    chain_candidates.append(name)

        visited = set()

        for root in chain_candidates:
            if root in visited:
                continue
            chain = [root]
            visited.add(root)

            curr = root
            # follow a 1→1 chain of identical types
            while True:
                nxt = self._find_single_output_successor(curr)
                if not nxt:
                    break
                c1 = self.graph.components[curr]
                c2 = self.graph.components[nxt]
                if c1.type != c2.type:
                    break
                chain.append(nxt)
                visited.add(nxt)
                curr = nxt

            if len(chain) > 1:
                self._consolidate_chain(chain)

    def _find_single_output_successor(self, comp_name):
        """Return downstream component if exactly one exists."""
        comp = self.graph.components[comp_name]
        outs = []
        for pin, net in comp.ports.items():
            # find other components on this net
            for cname, cobj in self.graph.components.items():
                if cname == comp_name:
                    continue
                if net in cobj.ports.values():
                    outs.append(cname)
        # must be exactly one successor
        return outs[0] if len(outs) == 1 else None

    def _consolidate_chain(self, chain):
        """Replace chain of BUF/INV with a single BUF×N or INV×N."""
        first = chain[0]
        last = chain[-1]
        first_comp = self.graph.components[first]
        last_comp = self.graph.components[last]

        # Input net = first input
        in_net = None
        out_net = None

        for pin, net in first_comp.ports.items():
            if net not in last_comp.ports.values():
                in_net = net
                break

        for pin, net in last_comp.ports.items():
            # find net not used as input to last
            if net not in first_comp.ports.values():
                out_net = net
                break

        # Make new consolidated component
        new_name = first + "_x" + str(len(chain))
        new_type = first_comp.type + "x" + str(len(chain))
        self.graph.add_component(new_name, new_type, ports={"A": in_net, "Y": out_net})

        # Remove old ones
        for c in chain:
            if c in self.graph.components:
                del self.graph.components[c]

  
    def _cluster_repeated_components(self, threshold=4):
        """
        Detects if many identical gates/components exist:
            U1: and2
            U2: and2
            U3: and2
            U4: and2
        → Replace with one pseudo-node: and2×4 block

        Only groups components that:
        - have identical type
        - have <= 3 ports
        - appear in large numbers
        """
        by_type = defaultdict(list)
        for name, comp in self.graph.components.items():
            by_type[comp.type].append(name)

        for ctype, arr in by_type.items():
            if len(arr) < threshold:
                continue

            # Make a cluster node
            cluster_name = f"{ctype}_cluster_{len(arr)}"
            self.graph.add_component(cluster_name, ctype + "_cluster",
                                     ports={})  # no pins, purely visual

            # Remove originals
            for c in arr:
                if c in self.graph.components:
                    del self.graph.components[c]

   
    def _collapse_simple_passive_pairs(self):
        """
        Safe tiny SPICE consolidation:
        - R1 series R2          → Rpairs block
        - R1 parallel R2        → Rpairp
        - C1 series R1 (RC cell)→ RCblock
        Only detects trivial 2-element topologies.

        Doesn't compute values; metadata only.
        """
        # Scan for two-component nets
        net_to_comps = defaultdict(list)
        for cname, comp in self.graph.components.items():
            for net in comp.ports.values():
                net_to_comps[net].append(cname)

        for net, comps in list(net_to_comps.items()):
            if len(comps) != 2:
                continue

            a, b = comps
            ca = self.graph.components.get(a)
            cb = self.graph.components.get(b)
            if not ca or not cb:
                continue

            types = {ca.type.lower(), cb.type.lower()}

            # R-R series/parallel
            if types == {"r"}:
                new_name = f"Rpair_{a}_{b}"
                self.graph.add_component(new_name, "Rpair", ports={"N": net})
                del self.graph.components[a]
                del self.graph.components[b]

            # R-C simple RC cell
            elif types == {"r", "c"}:
                new_name = f"RCblock_{a}_{b}"
                self.graph.add_component(new_name, "RCblock", ports={"N": net})
                del self.graph.components[a]
                del self.graph.components[b]


class Camera:
    def __init__(self, x=0, y=0, zoom=1.0):
        self.x = x       # world-space center X
        self.y = y       # world-space center Y
        self.zoom = zoom # zoom >= 0.2, <= 5

 
    def pan(self, dx, dy):
        """Move camera in world coords."""
        self.x += dx
        self.y += dy

    def zoom_in(self, factor=1.2):
        self.zoom *= factor
        if self.zoom > 5.0:
            self.zoom = 5.0

    def zoom_out(self, factor=1.2):
        self.zoom /= factor
        if self.zoom < 0.2:
            self.zoom = 0.2

 
    def world_to_screen(self, wx, wy, screen_w, screen_h):
        """
        Convert world coords (wx,wy) to integer screen coords.
        Center camera.x,camera.y at the middle of the screen.
        """
        sx = (wx - self.x) * self.zoom + screen_w // 2
        sy = (wy - self.y) * self.zoom + screen_h // 2
        return int(sx), int(sy)

 
    def point_visible(self, wx, wy, screen_w, screen_h, margin=4):
        """
        Quick check whether a point is likely on-screen.
        """
        sx, sy = self.world_to_screen(wx, wy, screen_w, screen_h)
        if -margin <= sx < screen_w + margin and -margin <= sy < screen_h + margin:
            return True
        return False


import math

class ASCIINetlistCameraRenderer:
    def __init__(self, graph, camera):
        """
        graph: NetlistSharedGraphModel
        camera: Camera instance
        """
        self.graph = graph
        self.camera = camera

        # box dimensions for components
        self.comp_w = 9
        self.comp_h = 3

    
    def _line_points(self, x0, y0, x1, y1):
        pts = []
        dx = abs(x1 - x0)
        dy = abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx - dy
        while True:
            pts.append((x0, y0))
            if x0 == x1 and y0 == y1:
                return pts
            e2 = err * 2
            if e2 > -dy:
                err -= dy
                x0 += sx
            if e2 < dx:
                err += dx
                y0 += sy


    def _draw_component(self, stdscr, comp, sw, sh):
        cx, cy = comp.x, comp.y
        if not self.camera.point_visible(cx, cy, sw, sh, margin=6):
            return

        sx, sy = self.camera.world_to_screen(cx, cy, sw, sh)

        # bounding box
        half_w = self.comp_w // 2
        half_h = self.comp_h // 2

        # box corners (screen-space)
        x0 = sx - half_w
        y0 = sy - half_h

        # draw box
        for dy in range(self.comp_h):
            for dx in range(self.comp_w):
                px = x0 + dx
                py = y0 + dy
                if dx < 0 or dy < 0:
                    continue

                # border
                if dy == 0 and 0 < dx < self.comp_w - 1:
                    ch = '-'
                elif dy == self.comp_h - 1 and 0 < dx < self.comp_w - 1:
                    ch = '-'
                elif dx == 0 and 0 < dy < self.comp_h - 1:
                    ch = '|'
                elif dx == self.comp_w - 1 and 0 < dy < self.comp_h - 1:
                    ch = '|'
                elif (dx, dy) == (0, 0) or (dx, dy) == (self.comp_w - 1, 0) \
                     or (dx, dy) == (0, self.comp_h - 1) \
                     or (dx, dy) == (self.comp_w - 1, self.comp_h - 1):
                    ch = '+'
                else:
                    ch = ' '

                try:
                    stdscr.addch(py, px, ch)
                except:
                    pass

        # center label
        label = comp.name
        lx = sx - len(label) // 2
        ly = sy
        try:
            stdscr.addstr(ly, lx, label[:self.comp_w])
        except:
            pass

        # tiny type indicator below box
        t = comp.type
        if t:
            t = t[:7]
            try:
                stdscr.addstr(ly + 1, sx - len(t)//2, t)
            except:
                pass


    def _draw_net(self, stdscr, net, sw, sh):
        # choose one representative coordinate:
        # use average of all connected components that reference it
        pts = []
        for cname, comp in self.graph.components.items():
            for pin, n in comp.ports.items():
                if n == net.name:
                    pts.append((comp.x, comp.y))

        if pts:
            x = sum(p[0] for p in pts) / len(pts)
            y = sum(p[1] for p in pts) / len(pts)
        else:
            # floating unattached net
            x, y = 0, 0

        if not self.camera.point_visible(x, y, sw, sh):
            return

        sx, sy = self.camera.world_to_screen(x, y, sw, sh)
        try:
            stdscr.addch(sy, sx, '*')
        except:
            pass

 
    def _draw_edges(self, stdscr, sw, sh):
        for cname, comp in self.graph.components.items():
            cx, cy = comp.x, comp.y

            for pin, netname in comp.ports.items():
                # find partner location (approximate net centroid)
                pts = []
                for cname2, comp2 in self.graph.components.items():
                    if cname2 == comp.name:
                        continue
                    for pin2, n2 in comp2.ports.items():
                        if n2 == netname:
                            pts.append((comp2.x, comp2.y))

                # if any, connect comp to centroid
                if pts:
                    nx = sum(p[0] for p in pts) / len(pts)
                    ny = sum(p[1] for p in pts) / len(pts)

                    if (self.camera.point_visible(cx, cy, sw, sh) or
                        self.camera.point_visible(nx, ny, sw, sh)):
                        sx0, sy0 = self.camera.world_to_screen(cx, cy, sw, sh)
                        sx1, sy1 = self.camera.world_to_screen(nx, ny, sw, sh)
                        for px, py in self._line_points(sx0, sy0, sx1, sy1):
                            try:
                                stdscr.addch(py, px, '.')
                            except:
                                pass

   
    def render(self, stdscr):
        stdscr.clear()
        sh, sw = stdscr.getmaxyx()

        # edges first (under)
        self._draw_edges(stdscr, sw, sh)

        # components (over)
        for cname, comp in self.graph.components.items():
            self._draw_component(stdscr, comp, sw, sh)

        # nets (over components slightly)
        for nname, net in self.graph.nets.items():
            self._draw_net(stdscr, net, sw, sh)

        stdscr.refresh()


from collections import deque

class LogicConeBrowser:
    def __init__(self, graph):
        """
        graph: NetlistSharedGraphModel with components + nets.
        """
        self.graph = graph

    def fanin_cone(self, start_component, depth=None):
        """
        Return subgraph of all components feeding into start_component.

        depth: optional integer to limit search radius.
        """
        visited_comps = set()
        visited_nets  = set()
        work = deque([(start_component, 0)])

        while work:
            comp_name, d = work.popleft()
            if comp_name in visited_comps:
                continue
            visited_comps.add(comp_name)

            comp = self.graph.components.get(comp_name)
            if not comp:
                continue

            # for each input net → find upstream components
            for pin, netname in comp.ports.items():
                visited_nets.add(netname)

                # find OTHER components on this net
                for cname2, comp2 in self.graph.components.items():
                    if cname2 == comp_name:
                        continue
                    if netname in comp2.ports.values():
                        # upstream component
                        if depth is None or d + 1 <= depth:
                            work.append((cname2, d + 1))

        return self._make_subgraph(visited_comps, visited_nets)

 
    def fanout_cone(self, start_component, depth=None):
        """
        Return subgraph of all components driven by start_component.
        """
        visited_comps = set()
        visited_nets  = set()
        work = deque([(start_component, 0)])

        while work:
            comp_name, d = work.popleft()
            if comp_name in visited_comps:
                continue
            visited_comps.add(comp_name)

            comp = self.graph.components.get(comp_name)
            if not comp:
                continue

            # for each output net → find downstream components
            for pin, netname in comp.ports.items():
                visited_nets.add(netname)
                # find receivers of this net
                for cname2, comp2 in self.graph.components.items():
                    if cname2 == comp_name:
                        continue
                    if netname in comp2.ports.values():
                        if depth is None or d + 1 <= depth:
                            work.append((cname2, d + 1))

        return self._make_subgraph(visited_comps, visited_nets)

 
    def _make_subgraph(self, comp_set, net_set):
        """
        Build a new lightweight NetlistSharedGraphModel
        containing only visited components + nets.
        """
        
        g2 = NetlistSharedGraphModel()

        for cname in comp_set:
            comp = self.graph.components[cname]
            g2.add_component(cname, comp.type, ports=dict(comp.ports))

        for nname in net_set:
            if nname in self.graph.nets:
                g2.add_net(nname, meta=dict(self.graph.nets[nname].meta))

        return g2
       
      


from collections import defaultdict

class ComponentHierarchyBrowser:
    def __init__(self, graph):
        """
        graph: NetlistSharedGraphModel with components and nets.
        - Each component MAY have:
            comp.meta["module"] = module name
            comp.meta["parent"] = parent module name
        Otherwise, all components belong to a default root.
        """
        self.graph = graph
        self.tree = self._build_tree()

  
    def _build_tree(self):
        """
        Return: dict { module_name : { 'parent':..., 'children':set(), 'components':set() } }
        """
        tree = defaultdict(lambda: {
            "parent": None,
            "children": set(),
            "components": set()
        })

        # 1. Determine module membership
        for cname, comp in self.graph.components.items():
            mod = comp.meta.get("module", "TOP")
            parent = comp.meta.get("parent", None)

            tree[mod]["components"].add(cname)
            if parent:
                tree[mod]["parent"] = parent
                tree[parent]["children"].add(mod)

        return dict(tree)

    def roots(self):
        """Return modules with no parent."""
        return [m for m, d in self.tree.items() if d["parent"] is None]

    def children(self, module_name):
        """List child modules."""
        return sorted(self.tree[module_name]["children"])

    def components(self, module_name):
        """List components directly under a module."""
        return sorted(self.tree[module_name]["components"])

    def subgraph(self, module_name):
        """
        Return NetlistSharedGraphModel of exactly the components in this module
        plus nets touched by those components.
        """
       
        g2 = NetlistSharedGraphModel()

        comp_names = self.tree[module_name]["components"]
        netset = set()

        # copy components
        for cname in comp_names:
            c = self.graph.components[cname]
            g2.add_component(cname, c.type, ports=dict(c.ports), meta=dict(c.meta))
            for n in c.ports.values():
                netset.add(n)

        # add nets
        for n in netset:
            if n in self.graph.nets:
                meta = dict(self.graph.nets[n].meta)
                g2.add_net(n, meta=meta)

        return g2

  
    def ascii_tree(self, mod="TOP", indent=0):
        """
        Produce a multi-line string of the hierarchy under mod.
        """
        s = "  " * indent + f"{mod}/\n"
        for cmod in sorted(self.tree[mod]["children"]):
            s += self.ascii_tree(cmod, indent + 1)
        return s


from collections import deque

class PathfinderBrowser:
    def __init__(self, graph):
        """
        graph: NetlistSharedGraphModel
            - graph.components: {name: ComponentNode}
            - graph.nets:       {name: NetNode}
        """
        self.graph = graph

   
    def _neighbors_of_component(self, cname):
        """Return nets connected to a component."""
        comp = self.graph.components.get(cname)
        if not comp:
            return []
        return list(comp.ports.values())

    def _neighbors_of_net(self, nname):
        """Return components attached to a net."""
        out = []
        for cname, comp in self.graph.components.items():
            if nname in comp.ports.values():
                out.append(cname)
        return out

   
    def shortest_path(self, start, goal):
        """
        Compute shortest structural path between two nodes
        (component or net names).
        """
        if start == goal:
            return [start]

        # BFS state: node → predecessor
        queue = deque()
        queue.append(start)
        visited = {start: None}

        while queue:
            cur = queue.popleft()

            # Determine neighbors based on type
            nbrs = self._neighbors(cur)

            for nxt in nbrs:
                if nxt not in visited:
                    visited[nxt] = cur
                    if nxt == goal:
                        return self._reconstruct_path(visited, goal)
                    queue.append(nxt)

        return None  # no path

    def _neighbors(self, name):
        """Return neighbors for either a component or net."""
        if name in self.graph.components:
            return self._neighbors_of_component(name)
        if name in self.graph.nets:
            return self._neighbors_of_net(name)
        return []

    def _reconstruct_path(self, visited, goal):
        """Reconstruct BFS predecessor chain."""
        path = []
        cur = goal
        while cur is not None:
            path.append(cur)
            cur = visited[cur]
        return list(reversed(path))

 
    def all_paths(self, start, goal, max_depth=12, max_paths=2000):
        """
        Return all simple paths (no repeated nodes) up to max_depth.

        max_depth protects against combinatorial explosion.
        max_paths stops runaway enumeration.
        """
        paths = []
        stack = [(start, [start])]

        while stack:
            cur, path = stack.pop()
            if len(path) > max_depth:
                continue

            for nxt in self._neighbors(cur):
                if nxt in path:
                    continue  # no cycles

                if nxt == goal:
                    paths.append(path + [goal])
                    if len(paths) >= max_paths:
                        return paths
                    continue

                stack.append((nxt, path + [nxt]))

        return paths

  
    def subgraph_for_path(self, path):
        """
        Build a NetlistSharedGraphModel representing the nodes along a path.
        """
       
        g2 = NetlistSharedGraphModel()

        # Components and nets along path
        for name in path:
            if name in self.graph.components:
                c = self.graph.components[name]
                g2.add_component(name, c.type, ports=dict(c.ports), meta=dict(c.meta))
            elif name in self.graph.nets:
                n = self.graph.nets[name]
                g2.add_net(name, meta=dict(n.meta))

        # implicitly
        return g2

 
    def format_path(self, path):
        """
        Produce an ASCII representation of a structural path.
        Example:
            U3 -> n14 -> U7 -> n_out
        """
        if not path:
            return "(no path)"

        out = []
        for name in path:
            if name in self.graph.components:
                out.append(f"[{name}]")
            else:
                out.append(name)
        return " -> ".join(out)

class NetlistOverBrowser:
    """
    High-level controller for TUI browsing of a netlist.

    Responsibilities:
      • Maintain current graph/subgraphs
      • Track selected component
      • Handle key presses
      • Switch modes (full view, fanin, fanout, path)
      • Invoke camera + renderer
    """

    def __init__(self, full_graph):
        self.full_graph = full_graph
        self.current_graph = full_graph  # may change temporarily
        self.camera = Camera(0, 0, 1.0)
        self.renderer = ASCIINetlistCameraRenderer(self.current_graph, self.camera)

        # browsing helpers
        self.cone = LogicConeBrowser(full_graph)
        self.pathfind = PathfinderBrowser(full_graph)

        # selection
        self._component_list = sorted(full_graph.components.keys())
        self._selected_index = 0

        # view mode
        self.mode = "FULL"   # FULL | FANIN | FANOUT | PATH

        # path-mode temporary
        self._path_target = None

  
    def selected(self):
        if not self._component_list:
            return None
        return self._component_list[self._selected_index]

    def next_component(self):
        if not self._component_list:
            return
        self._selected_index = (self._selected_index + 1) % len(self._component_list)

    def prev_component(self):
        if not self._component_list:
            return
        self._selected_index = (self._selected_index - 1) % len(self._component_list)

 
    def set_full_mode(self):
        self.current_graph = self.full_graph
        self.renderer.graph = self.current_graph
        self.mode = "FULL"

    def set_fanin_mode(self):
        c = self.selected()
        if c:
            self.current_graph = self.cone.fanin_cone(c)
            self.renderer.graph = self.current_graph
            self.mode = f"FANIN({c})"

    def set_fanout_mode(self):
        c = self.selected()
        if c:
            self.current_graph = self.cone.fanout_cone(c)
            self.renderer.graph = self.current_graph
            self.mode = f"FANOUT({c})"

    def prepare_path_mode(self):
        """First press sets target, second press resolves."""
        c = self.selected()
        if not self._path_target:
            self._path_target = c
            self.mode = f"PATH(start={c})"
        else:
            start = self._path_target
            goal = c
            self._path_target = None
            p = self.pathfind.shortest_path(start, goal)
            if p:
                self.current_graph = self.pathfind.subgraph_for_path(p)
                self.renderer.graph = self.current_graph
                self.mode = f"PATH({start}->{goal})"
            else:
                self.mode = f"PATH(no path)"

  
    def handle_key(self, ch):
        if ch == ord('q'):
            return False  # exit

        # navigation
        if ch == ord('j'):
            self.next_component()
        elif ch == ord('k'):
            self.prev_component()

        # camera controls
        elif ch == ord('w'):
            self.camera.pan(0, -2)
        elif ch == ord('s'):
            self.camera.pan(0,  2)
        elif ch == ord('a'):
            self.camera.pan(-2, 0)
        elif ch == ord('d'):
            self.camera.pan( 2, 0)
        elif ch == ord('+'):
            self.camera.zoom_in()
        elif ch == ord('-'):
            self.camera.zoom_out()

        # view-mode keys
        elif ch == ord('f'):
            self.set_full_mode()
        elif ch == ord('i'):
            self.set_fanin_mode()
        elif ch == ord('o'):
            self.set_fanout_mode()
        elif ch == ord('p'):
            self.prepare_path_mode()

        return True

  
    def _draw_status(self, stdscr):
        h, w = stdscr.getmaxyx()
        sel = self.selected()
        status = f"Mode: {self.mode} | Selected: {sel} | Keys: j/k next | w/a/s/d pan | +/- zoom | f full | i in | o out | p path | q quit"
        stdscr.addstr(0, 0, status[:w-1])

  
    def step(self, stdscr):
        self.renderer.graph = self.current_graph
        self.renderer.render(stdscr)
        self._draw_status(stdscr)


import curses

def netlist_browser_curses(full_graph):
    browser = NetlistOverBrowser(full_graph)

    def main(stdscr):
        curses.curs_set(0)
        stdscr.nodelay(False)
        stdscr.keypad(True)

        while True:
            browser.step(stdscr)
            ch = stdscr.getch()
            if not browser.handle_key(ch):
                break

    curses.wrapper(main)


import sys
import os

def print_help():
    print("""
NetlistOverBrowser — Interactive ASCII Netlist Browser (Not usable yet)
------------------------------------------------------

Usage:
    netlistbrowser <file1> [file2] ...

Files may be:
    • SPICE (.sp, .cir, .spi, etc.)
    • Struct. Verilog (.v)

Multiple input files are combined into one netlist graph.

Controls:
    q       Quit
    j/k     Move selection down/up
    w/a/s/d Pan camera
    + / -   Zoom in/zoom out

    f       Full netlist view
    i       Fan-in cone of selected component
    o       Fan-out cone of selected component

    p       Two-step shortest path search:
              press p on source component,
              move to target, press p again.

Examples:
    netlistbrowser top.sp
    netlistbrowser gates.v wiring.sp

    """.strip())

def load_text_file(path):
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()

def detect_format(path):
    p = path.lower()
    if p.endswith(".v"):
        return "verilog"
    # crude heuristic: treat anything else as SPICE-like
    return "spice"

def run_app(paths):
    g = NetlistSharedGraphModel()


    for path in paths:
        text = load_text_file(path)
        fmt = detect_format(path)

        if fmt == "verilog":
            insts = parse_verilog_structural(text)
        else:
            insts = parse_spice_file(text)

        for inst in insts:
            
            g.add_component(inst["name"], inst["type"], inst["ports"], **inst["meta"])

    # maybe maybe maybe
    CursesSafeNetlistComponentConsolidation(g).consolidate()
  
    tmp_nodes = {}

    # component nodes
    for cname in g.components:
        tmp_nodes[cname] = type("TmpNode", (), {"x": 0, "y": 0})()

    # net nodes
    for nname in g.nets:
        tmp_nodes[nname] = type("TmpNode", (), {"x": 0, "y": 0})()

    # edges = component ↔ net
    tmp_edges = []
    for comp in g.components.values():
        for pin, net in comp.ports.items():
            tmp_edges.append(
                type("TmpEdge", (), {"nodes": [comp.name, net], "kind": "simple"})()
            )


    sugiyama_layout(tmp_nodes, tmp_edges)

   
    for cname, comp in g.components.items():
        if cname in tmp_nodes:
            comp.x = tmp_nodes[cname].x
            comp.y = tmp_nodes[cname].y

    for nname, net in g.nets.items():
        if nname in tmp_nodes:
            net.x = tmp_nodes[nname].x
            net.y = tmp_nodes[nname].y


    netlist_browser_curses(g)


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        print_help()
        sys.exit(0)

    paths = []
    for a in sys.argv[1:]:
        if os.path.isfile(a):
            paths.append(a)
        else:
            print(f"Warning: '{a}' is not a file; skipping")

    if not paths:
        print("No valid files supplied.\n")
        print_help()
        sys.exit(1)

    run_app(paths)

def delver_netlist_viewer(obj, ctx=None):
    """
    Delver-compatible entry point.
    """
    g = obj
    if not isinstance(obj, NetlistSharedGraphModel):
        g = load_netlist_into_graph(obj)
    netlist_browser_curses(g)
    return ctx


if __name__ == "__main__":
    main()

