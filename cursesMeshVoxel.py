#!/usr/bin/env python3
import curses, sys, os, struct, math, numpy as np, time

# ------------------------------------------------------------
# Loaders
# ------------------------------------------------------------

def load_obj(path):
    vs, fs = [], []
    with open(path, "r", errors="ignore") as f:
        for line in f:
            if line.startswith("v "):
                _, x, y, z = line.split()[:4]
                vs.append((float(x), float(y), float(z)))
            elif line.startswith("f "):
                parts = line.split()[1:]
                face = []
                for p in parts:
                    face.append(int(p.split("/")[0]) - 1)
                fs.append(face)
    return np.array(vs, float), fs

def load_ply(path):
    with open(path) as f:
        header = []
        for line in f:
            header.append(line)
            if line.strip() == "end_header":
                break
    nv = nf = 0
    for i,l in enumerate(header):
        if l.startswith("element vertex"):
            nv = int(l.split()[2])
        if l.startswith("element face"):
            nf = int(l.split()[2])
    data = open(path).read().split("end_header\n",1)[1].strip().splitlines()
    vs = [tuple(map(float,line.split()[:3])) for line in data[:nv]]
    fs = []
    for line in data[nv:nv+nf]:
        parts=line.split()
        n=int(parts[0])
        fs.append([int(x) for x in parts[1:1+n]])
    return np.array(vs,float), fs

def load_stl(path):
    with open(path,'rb') as f:
        hdr=f.read(80)
        tri_count=struct.unpack('<I', f.read(4))[0]
        vs=[]
        for _ in range(tri_count):
            f.read(12)
            p1=struct.unpack('<3f',f.read(12))
            p2=struct.unpack('<3f',f.read(12))
            p3=struct.unpack('<3f',f.read(12))
            f.read(2)
            vs.extend([p1,p2,p3])
    # dedup
    uniq={}
    out=[]
    for v in vs:
        if v not in uniq:
            uniq[v]=len(uniq)
            out.append(v)
    idx=[uniq[v] for v in vs]
    fs=[idx[i:i+3] for i in range(0,len(idx),3)]
    return np.array(out,float), fs

def load_stl_ascii(path):
    vs=[]
    with open(path) as f:
        tri=[]
        for line in f:
            w=line.strip().split()
            if len(w)>=4 and w[0]=="vertex":
                tri.append((float(w[1]),float(w[2]),float(w[3])))
                if len(tri)==3:
                    vs.extend(tri)
                    tri=[]
    uniq={}
    out=[]
    for v in vs:
        if v not in uniq:
            uniq[v]=len(uniq)
            out.append(v)
    idx=[uniq[v] for v in vs]
    fs=[idx[i:i+3] for i in range(0,len(idx),3)]
    return np.array(out,float), fs

def load_binvox(path):
    with open(path,"rb") as f:
        header=[]
        while True:
            line=f.readline().decode()
            header.append(line)
            if line.startswith("data"):
                break
        dim=[int(x) for x in header if x.startswith("dim")][0].split()[1:]
        dim=tuple(map(int,dim))
        vox=np.frombuffer(f.read(),dtype=np.uint8).astype(np.uint8)
        # Run-length decode
        out=np.zeros(dim[0]*dim[1]*dim[2],dtype=np.uint8)
        idx=0
        i=0
        while i<len(vox):
            val=vox[i]; cnt=vox[i+1]; i+=2
            out[idx:idx+cnt]=val
            idx+=cnt
        vox=out.reshape(dim)
        # Adaptive scaling
        m=max(dim)
        if m>256:
            s=m/96
            xs=tuple(max(1,int(round(d/s))) for d in dim)
            # nearest downsample
            vox=vox[::int(round(s)),::int(round(s)),::int(round(s))]
        return vox

def load_npy(path):
    arr=np.load(path)
    if arr.ndim==2 and arr.shape[1]==3:
        return arr.astype(float), []
    if arr.ndim==3:
        return None, arr
    raise ValueError("NPY must be Nx3 (points) or 3D (voxel)")

def load_any(path):
    p=path.lower()
    if p.endswith(".obj"): return (*load_obj(path), "mesh")
    if p.endswith(".ply"): return (*load_ply(path), "mesh")
    if p.endswith(".stl"):
        try: return (*load_stl(path), "mesh")
        except: return (*load_stl_ascii(path), "mesh")
    if p.endswith(".npy"):
        pc,vox=load_npy(path)
        return (pc,[], "point") if pc is not None else (None,vox,"voxel")
    if p.endswith(".binvox"):
        vox=load_binvox(path)
        return (None,vox,"voxel")
    raise ValueError("Unsupported format")

# ------------------------------------------------------------
# Geometry Processing
# ------------------------------------------------------------

def compute_vertex_normals(vs, fs):
    vnorm = np.zeros_like(vs)
    for f in fs:
        if len(f) < 3:
            continue  # skip degenerate faces
        v0 = f[0]
        for i in range(1, len(f) - 1):
            a, b, c = v0, f[i], f[i + 1]
            v1 = vs[b] - vs[a]
            v2 = vs[c] - vs[a]
            n = np.cross(v1, v2)
            nlen = np.linalg.norm(n) + 1e-9
            n /= nlen
            vnorm[a] += n
            vnorm[b] += n
            vnorm[c] += n
    nl = np.linalg.norm(vnorm, axis=1) + 1e-9
    vnorm /= nl[:, None]
    return vnorm


def normalize(vs):
    c=vs.mean(0)
    vs=vs-c
    r=np.max(np.linalg.norm(vs,axis=1))
    return vs/(r+1e-9)

# ------------------------------------------------------------
# Camera
# ------------------------------------------------------------

class Cam:
    def __init__(self):
        # position in world space
        self.pos = np.array([0.0, 0.0, 2.5])
        # rotation angles (yaw, pitch, roll)
        self.ry = 0.0  # yaw
        self.rx = 0.0  # pitch
        self.rz = 0.0  # roll
        # movement sensitivity
        self.speed = 0.2
        # zoom / scale factor
        self.zoom = 1.0
        # projection toggle
        self.perspective = True

    def mat(self):
        """Return 3×3 rotation matrix."""
        cx, sx = math.cos(self.rx), math.sin(self.rx)
        cy, sy = math.cos(self.ry), math.sin(self.ry)
        cz, sz = math.cos(self.rz), math.sin(self.rz)
        Rx = np.array([[1,0,0],[0,cx,-sx],[0,sx,cx]])
        Ry = np.array([[cy,0,sy],[0,1,0],[-sy,0,cy]])
        Rz = np.array([[cz,-sz,0],[sz,cz,0],[0,0,1]])
        return Rz @ Ry @ Rx

    def move_local(self, dx, dy, dz):
        """Move camera in its local coordinate system."""
        R = self.mat()
        move = np.array([dx, dy, dz])
        self.pos += R @ move * self.speed


# ------------------------------------------------------------
# Projection and Rendering
# ------------------------------------------------------------

def project_points(vs, cam, h, w):
    R = cam.mat()
    pts = (vs - cam.pos) @ R.T
    if cam.perspective:
        zs = pts[:,2] + 1e-6
        xs = pts[:,0] / zs
        ys = pts[:,1] / zs
    else:
        zs = pts[:,2]
        xs, ys = pts[:,0], pts[:,1]
    xs = (xs * (w * 0.4) * cam.zoom + w/2).astype(int)
    ys = (-ys * (h * 0.4) * cam.zoom + h/2).astype(int)
    return xs, ys, zs

# ------------------------------------------------------------
# Shading Modes
# ------------------------------------------------------------

ASCII = " .:-=+*#%@"
BLOCK = " ░▒▓█"

def shade_ascii(t):
    i = int(t * (len(ASCII)-1))
    return ASCII[max(0,min(len(ASCII)-1,i))]

def shade_block(t):
    i = int(t * (len(BLOCK)-1))
    return BLOCK[max(0,min(len(BLOCK)-1,i))]

def braille_render(screen, pts):
    # pts: list of (x,y)
    # convert into 2x4 braille cell grid
    h, w = screen.getmaxyx()
    grid_w = w
    grid_h = h
    bw = grid_w
    bh = grid_h
    buf = [[0]*bw for _ in range(bh)]
    for x,y in pts:
        if 0<=x<bw and 0<=y<bh:
            buf[y][x]=1
    # output braille characters
    # braille pattern is 2 wide, 4 tall per cell
    for cy in range(0,bh,4):
        for cx in range(0,bw,2):
            bits=0
            for dy in range(4):
                for dx in range(2):
                    if cy+dy<bh and cx+dx<bw and buf[cy+dy][cx+dx]:
                        # bit positions in braille cell
                        bmap = dy*2+dx
                        bits |= (1<<bmap)
            ch = chr(0x2800 + bits)
            try: screen.addstr(cy//4, cx//2, ch)
            except: pass

# ------------------------------------------------------------
# Main Renderer
# ------------------------------------------------------------

def draw_point(screen, xs, ys, zs, shade_mode):
    h,w = screen.getmaxyx()
    depth = {}

    for x,y,z in zip(xs,ys,zs):
        if 0<=x<w and 0<=y<h:
            k=(y,x)
            if k not in depth or z<depth[k]:
                depth[k]=z

    if shade_mode == 2:
        braille_render(screen, [(x,y) for (y,x) in depth.keys()])
        return

    for (y,x),z in depth.items():
        t = min(1.0, max(0.0, (1 - z)))
        c = shade_ascii(t) if shade_mode==0 else shade_block(t)
        try: screen.addch(y,x,c)
        except: pass

def draw_wire(screen, vs, fs, cam, shade_mode):
    h,w = screen.getmaxyx()
    xs,ys,zs = project_points(vs, cam, h, w)
    for f in fs:
        for i in range(len(f)):
            a=f[i]; b=f[(i+1)%len(f)]
            x1,y1 = xs[a], ys[a]
            x2,y2 = xs[b], ys[b]
            dx = abs(x2-x1); dy = -abs(y2-y1)
            sx = 1 if x1<x2 else -1
            sy = 1 if y1<y2 else -1
            err = dx+dy
            while True:
                if 0<=x1<w and 0<=y1<h:
                    try:
                        screen.addch(y1,x1,'#')
                    except:pass
                if x1==x2 and y1==y2: break
                e2 = 2*err
                if e2>=dy:
                    err+=dy
                    x1+=sx
                if e2<=dx:
                    err+=dx
                    y1+=sy

def draw_shaded(screen, vs, fs, vnorm, cam, shade_mode):
    h, w = screen.getmaxyx()
    xs, ys, zs = project_points(vs, cam, h, w)
    depth = {}
    for f in fs:
        if len(f) < 3:
            continue
        v0 = f[0]
        for i in range(1, len(f) - 1):
            a, b, c = v0, f[i], f[i + 1]
            A, B, C = vs[a], vs[b], vs[c]
            NA, NB, NC = vnorm[a], vnorm[b], vnorm[c]
            for t1 in np.linspace(0, 1, 6):
                for t2 in np.linspace(0, 1 - t1, 6):
                    p = A*(1 - t1 - t2) + B*t1 + C*t2
                    n = NA*(1 - t1 - t2) + NB*t1 + NC*t2
                    x, y, z = project_points(np.array([p]), cam, h, w)
                    x, y, z = int(x[0]), int(y[0]), z[0]
                    if 0 <= x < w and 0 <= y < h:
                        k = (y, x)
                        if k not in depth or z < depth[k][0]:
                            depth[k] = (z, n)


    if shade_mode == 2:
        braille_render(screen, [(x, y) for (y, x) in depth.keys()])
        return

    for (y, x), (z, nrm) in depth.items():
        t = nrm[2] * 0.5 + 0.5
        c = shade_ascii(t) if shade_mode == 0 else shade_block(t)
        try:
            screen.addch(y, x, c)
        except:
            pass


def draw_voxel(screen, vox, cam, shade_mode):
    h,w=screen.getmaxyx()
    # sample cube points into point cloud (sparse)
    pts=np.argwhere(vox>0)
    if len(pts)==0: return
    pts = pts.astype(float)
    pts = normalize(pts)
    xs,ys,zs = project_points(pts, cam, h, w)
    draw_point(screen, xs, ys, zs, shade_mode)

# ------------------------------------------------------------
# UI Keybindings / Modes
# ------------------------------------------------------------

MODE_POINT = 0
MODE_WIRE  = 1
MODE_SHADE = 2
MODE_VOXEL = 3
MODE_NAMES = ["Point", "Wireframe", "Shaded", "Voxel"]

SHADE_ASCII  = 0
SHADE_BLOCK  = 1
SHADE_BRAILLE= 2
SHADE_NAMES  = ["ASCII", "Block", "Braille"]

# ------------------------------------------------------------
# File Loader / Detector
# ------------------------------------------------------------

def guess_loader(path):
    p=path.lower()
    if p.endswith(".obj"): return load_obj
    if p.endswith(".ply"): return load_ply
    if p.endswith(".stl"): return load_stl
    if p.endswith(".npy"): return load_npy
    if p.endswith(".binvox"): return load_binvox
    raise ValueError("Unknown format: "+path)

# ------------------------------------------------------------
# Main Viewer Loop
# ------------------------------------------------------------

def viewer(stdscr, path):
    spin = False

    curses.curs_set(0)
    stdscr.nodelay(True)

    pc, vox, kind = load_any(path)

    cam = Cam()
    mode = MODE_WIRE
    shade_mode = SHADE_ASCII

    if kind == "mesh":
        vs, fs = pc, vox
        vnorm = compute_vertex_normals(vs, fs)
        vox = None
    elif kind == "point":
        vs = pc
        fs = []
        vnorm = None
        vox = None
    elif kind == "voxel":
        vox = vox
        vs = None
        fs = []
        vnorm = None


    while True:
        stdscr.clear()
        h,w = stdscr.getmaxyx()
        stdscr.addstr(0,0,f"{path}   [Mode: {MODE_NAMES[mode]}]  [Shade: {SHADE_NAMES[shade_mode]}]")
        
                # Draw control hints at bottom of screen
        help_lines = [
            "[Arrows] Rotate   [WASD/QE] Move   [+/-] Zoom   [P] Toggle Projection",
            "[M] Mode   [T] Shading   [Space] Spin   [R] Reset   [O] Open File   [Q/Esc] Quit"
        ]
        for i, line in enumerate(help_lines):
            try:
                stdscr.addstr(h - 2 + i - len(help_lines), 0, line[:w-1])
            except:
                pass


        if mode==MODE_POINT and vs is not None:
            xs,ys,zs = project_points(vs, cam, h, w)
            draw_point(stdscr, xs, ys, zs, shade_mode)
        elif mode==MODE_WIRE and vs is not None:
            draw_wire(stdscr, vs, fs, cam, shade_mode)
        elif mode==MODE_SHADE and vs is not None:
            draw_shaded(stdscr, vs, fs, vnorm, cam, shade_mode)
        elif mode==MODE_VOXEL and vox is not None:
            draw_voxel(stdscr, vox, cam, shade_mode)

        stdscr.refresh()
        k = stdscr.getch()

        if k in (ord('Q'),27):
            break

        if k==curses.KEY_RIGHT:
            cam.ry -= 0.1
        elif k==curses.KEY_LEFT:
            cam.ry += 0.1
        elif k==curses.KEY_DOWN:
            cam.rx -= 0.1
        elif k==curses.KEY_UP:
            cam.rx += 0.1

        # pan
        elif k == ord('w'):
            cam.move_local(0, 0, -1)   # forward
        elif k == ord('s'):
            cam.move_local(0, 0, 1)    # backward
        elif k == ord('d'):
            cam.move_local(-1, 0, 0)   # left
        elif k == ord('a'):
            cam.move_local(1, 0, 0)    # right
        elif k == ord('q'):
            cam.move_local(0, 1, 0)    # up
        elif k == ord('e'):
            cam.move_local(0, -1, 0)   # down
            
        elif k == ord('z'):
            cam.rz += 0.05
        elif k == ord('x'):
            cam.rz -= 0.05
            
        elif k == ord('p'):
            cam.perspective = not cam.perspective

        elif k == ord('['):
            # move camera forward (dolly in)
            cam.move_local(0, 0, -1)
        elif k == ord(']'):
            # move camera backward (dolly out)
            cam.move_local(0, 0, 1)
        elif k == ord(','):
            cam.speed = max(0.05, cam.speed * 0.8)
        elif k == ord('.'):
            cam.speed *= 1.25


        elif k == ord('Z'):
            cam.rz -= 0.1
        elif k == ord(' '):
            spin = not spin

        if spin:
            cam.ry += 0.03
            time.sleep(0.025)


        elif k==ord('+') or k==ord('='):
            cam.zoom *= 1.1
        elif k==ord('-'):
            cam.zoom /= 1.1

        elif k==ord('m'):
            mode = (mode+1)%4
        elif k==ord('t'):
            shade_mode = (shade_mode+1)%3

        elif k==ord('r'):
            cam = Cam()

        elif k==ord('o'):
            curses.curs_set(1)
            curses.echo()
            stdscr.addstr(h-1,0,"Open file: ")
            p = stdscr.getstr().decode("utf-8")
            curses.noecho()
            curses.curs_set(0)
            try:
                loader = guess_loader(p)
                kind, data = loader(p)
                path = p
                if kind=="mesh":
                    vs,fs=data
                    vnorm=compute_vertex_normals(vs,fs)
                    vox=None
                elif kind=="points":
                    vs=data
                    fs=[]
                    vnorm=None
                    vox=None
                elif kind=="vox":
                    vox=data
                    vs=None
                    fs=[]
                    vnorm=None
            except Exception:
                pass


# ------------------------------------------------------------
# Entry point
# ------------------------------------------------------------

# ------------------------------------------------------------
# Demo Shape Generators
# ------------------------------------------------------------
import tempfile

def demo_tetra():
    # Simple convex polyhedron (tetrahedron) as OBJ
    obj = """# Tetrahedron
v 0 0 0
v 1 0 0
v 0.5 0.866 0
v 0.5 0.288 0.816
f 1 2 3
f 1 2 4
f 2 3 4
f 3 1 4
"""
    f = tempfile.NamedTemporaryFile(delete=False, suffix=".obj")
    f.write(obj.encode("utf-8"))
    f.close()
    return f.name

def demo_sphere(n=32):
    # Generate a sphere point cloud
    import numpy as np
    phi = np.linspace(0, np.pi, n)
    theta = np.linspace(0, 2*np.pi, n*2)
    phi,theta = np.meshgrid(phi,theta)
    r=1
    x = r*np.sin(phi)*np.cos(theta)
    y = r*np.sin(phi)*np.sin(theta)
    z = r*np.cos(phi)
    pts = np.vstack([x.flatten(), y.flatten(), z.flatten()]).T
    f = tempfile.NamedTemporaryFile(delete=False, suffix=".npy")
    np.save(f.name, pts)
    return f.name

def demo_voxel(size=32):
    # Solid voxel cube
    import numpy as np
    vox = np.ones((size,size,size), dtype=bool)
    f = tempfile.NamedTemporaryFile(delete=False, suffix=".npy")
    np.save(f.name, vox)
    return f.name

# ------------------------------------------------------------
# Enhanced Entry Dispatcher
# ------------------------------------------------------------
def demo_dispatch(name):
    name = name.lower()
    if name == "basic":
        return demo_tetra()
    elif name == "sphere":
        return demo_sphere()
    elif name == "voxel":
        return demo_voxel()
    else:
        raise ValueError("Unknown demo: " + name)


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("file", nargs="?", help="Model to open")
    parser.add_argument("--demo", help="Generate and open demo: basic | sphere | voxel")
    args = parser.parse_args()

    if args.demo:
        path = demo_dispatch(args.demo)
        curses.wrapper(viewer, path)
        return

    if not args.file:
        print("Usage:")
        print("  python cursed3d.py mymodel.obj")
        print("  python cursed3d.py --demo basic")
        print("  python cursed3d.py --demo sphere")
        print("  python cursed3d.py --demo voxel")
        return

    curses.wrapper(viewer, args.file)

def delver_3d_view(obj, ctx=None):
    """
    Delver-compatible entry point.
    Accepts any supported 3D file path.
    """
    import curses
    curses.wrapper(lambda scr: viewer(scr, obj))
    return ctx


if __name__=="__main__":
    main()

