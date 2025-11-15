#!/usr/bin/env python3
# ============================================================
# 
# Node / HierarchicalFile / Camera / ASCII Mapping / Dithering
# ============================================================

import sys
import io
import struct
import numpy as np
import curses

# ------------------------------------------------------------
# Basic Node structure (similar to  original)
# ------------------------------------------------------------

class Node:
    """
    Generic tree node used throughout the DICOM viewer.
    Holds:
        - name
        - type (string label)
        - shape (for arrays)
        - children
        - data_loader (callable or None)
        - parent     (back-pointer)
    """
    def __init__(self, name, type, shape=None, children=None,
                 data_loader=None, parent=None, depth=0):
        self.name = name
        self.type = type
        self.shape = shape
        self.children = children or []
        self.data_loader = data_loader
        self.parent = parent
        self.depth = depth

        for ch in self.children:
            ch.parent = self

    def add_child(self, child):
        child.parent = self
        self.children.append(child)

# ------------------------------------------------------------
# HierarchicalFile
# ------------------------------------------------------------

class HierarchicalFile:
    """
    Simple container holding a root Node.
    Mirrors earlier abstraction, but minimal.
    """
    def __init__(self, root):
        self.root = root

# ------------------------------------------------------------
# Camera for pan/zoom behavior (image-space)
# ------------------------------------------------------------

class Camera:
    """
    Camera used for 2D pan+zoom.
    """
    def __init__(self):
        self.ox = 0.0   # offset x in image coords
        self.oy = 0.0   # offset y in image coords
        self.zoom = 1.0 # scale factor
        self.mode = "raster"  # the DICOM viewer uses raster only

    def pan(self, dx, dy):
        """
        Pan by dx, dy in *screen* pixels converted to image coords.
        """
        self.ox += dx / self.zoom
        self.oy += dy / self.zoom

    def zoom_at(self, factor, cx, cy):
        """
        Zoom at a screen point (cx, cy) so zoom is centered.
        """
        old_zoom = self.zoom
        new_zoom = old_zoom * factor
        if new_zoom < 0.02:
            return

        # Recalculate offsets so center point stays fixed.
        ix = self.ox + cx / old_zoom
        iy = self.oy + cy / old_zoom
        self.zoom = new_zoom
        self.ox = ix - cx / new_zoom
        self.oy = iy - cy / new_zoom

# ------------------------------------------------------------
# ASCII grayscale mapping
# ------------------------------------------------------------

ASCII_CHARS = " .:-=+*#%@"

def gray_to_ascii(arr, dither=False):
    """
    Convert a 2D float array in [0,1] to ASCII chars.
    Returns:
        chars 2D array of dtype '<U1'
    If dither=True, apply Floyd–Steinberg dithering.
    """
    arr = arr.astype(np.float32).copy()
    arr -= arr.min()
    mnmx = arr.max()
    if mnmx > 1e-9:
        arr /= mnmx

    if dither:
        arr = floyd_steinberg(arr)

    idx = (arr * (len(ASCII_CHARS) - 1)).astype(int)
    return np.take(list(ASCII_CHARS), idx)

# ------------------------------------------------------------
# Floyd–Steinberg Dithering
# ------------------------------------------------------------

def floyd_steinberg(arr):
    """
    Classic Floyd–Steinberg dithering: modifies and returns arr in-place.
    arr should be 2D uint8 or float in [0,1].
    """

    h, w = arr.shape
    for y in range(h - 1):
        for x in range(1, w - 1):
            old = arr[y, x]
            newv = round(old * (len(ASCII_CHARS) - 1)) / (len(ASCII_CHARS) - 1)
            arr[y, x] = newv
            diff = old - newv

            arr[y, x+1]     += diff * 7 / 16
            arr[y+1, x-1]   += diff * 3 / 16
            arr[y+1, x]     += diff * 5 / 16
            arr[y+1, x+1]   += diff * 1 / 16

    return np.clip(arr, 0, 1)

# ------------------------------------------------------------
# Utility: slice and resize to fit screen
# ------------------------------------------------------------

def extract_view(arr, cam, out_h, out_w):
    """
    Extract a region from arr (H x W) into a smaller region out_h x out_w,
    applying camera zoom/offset.
    Returns a 2D float array in [0,1].
    """
    H, W = arr.shape
    uh = out_h / cam.zoom
    uw = out_w / cam.zoom

    # Bound camera offsets:
    oy = min(max(cam.oy, 0), max(0, H - uh))
    ox = min(max(cam.ox, 0), max(0, W - uw))

    iy0 = max(0, int(oy))
    ix0 = max(0, int(ox))
    iy1 = min(int(iy0 + uh), H)
    ix1 = min(int(ix0 + uw), W)

    region = arr[iy0:iy1, ix0:ix1]
    rh, rw = region.shape

    # If region is empty, create a blank
    if rh == 0 or rw == 0:
        return np.zeros((out_h, out_w), dtype=np.float32)

    ys = np.linspace(0, rh - 1, out_h).astype(int)
    xs = np.linspace(0, rw - 1, out_w).astype(int)

    return region[ys][:, xs].astype(np.float32)


# ============================================================
#  MINIMAL DICOM PARSER (with optional pydicom fallback)
# ============================================================

# Try pydicom fallback
try:
    import pydicom
    HAVE_PYDICOM = True
except Exception:
    HAVE_PYDICOM = False


# ------------------------------------------------------------
# Helpers
# ------------------------------------------------------------

def _read_u16(f, endian="<"):
    return struct.unpack(endian + "H", f.read(2))[0]

def _read_u32(f, endian="<"):
    return struct.unpack(endian + "I", f.read(4))[0]

def _read_tag(f, endian="<"):
    """Reads a (group, element) pair."""
    g = _read_u16(f, endian)
    e = _read_u16(f, endian)
    return (g, e)

def _read_VR(f):
    """Read 2 VR bytes."""
    return f.read(2).decode(errors="replace")

# ------------------------------------------------------------
# DICOM value representation types that use 32-bit lengths
# ------------------------------------------------------------
VR_32BIT = {
    "OB","OD","OF","OL","OW","SQ","UC","UR","UT","UN"
}


# ------------------------------------------------------------
# Minimal explicit/implicit VR Little Endian parser
# ------------------------------------------------------------

class MinimalDicomParser:
    """
    Very small DICOM parser sufficient for uncompressed pixel data.
    Supports:
        - Explicit VR Little Endian
        - Implicit VR Little Endian
    Does NOT support:
        - Big Endian
        - Compressed PixelData
    """

    def __init__(self, data):
        """
        data: bytes or file-like
        """
        if isinstance(data, (bytes, bytearray)):
            self.f = io.BytesIO(data)
        elif hasattr(data, "read"):
            self.f = data
            self.f.seek(0)
        elif isinstance(data, str):
            self.f = open(data, "rb")
        else:
            raise TypeError("Unsupported input to MinimalDicomParser")

        self.endian = "<"
        self.implicit_vr = False
        self.metadata = {}
        self.raw_tags = {}
        self.pixel_data = None
        self.pixel_data_length = 0

    # --------------------------------------------------------
    # Main parse
    # --------------------------------------------------------

    def parse(self):
        f = self.f

        # Basic DICOM prefix
        f.seek(128)
        magic = f.read(4)
        if magic != b"DICM":
            # No prefix; assume file starts at 0 with data elements
            f.seek(0)

        # Read until PixelData found or EOF
        while True:
            tag_pos = f.tell()
            tag = f.read(4)
            if len(tag) < 4:
                break  # EOF

            group, element = struct.unpack(self.endian + "HH", tag)
            tag_tuple = (group, element)

            # (7FE0,0010) is PixelData
            is_pixel_data = (group == 0x7FE0 and element == 0x0010)

            # Read VR (Explicit VR maybe)
            if not self.implicit_vr:
                vr = f.read(2)
                if len(vr) < 2:
                    break
                vr = vr.decode(errors="replace")

                if vr in VR_32BIT:
                    # Skip 2 bytes, read 32-bit length
                    f.read(2)
                    length = _read_u32(f, self.endian)
                else:
                    # 16-bit length
                    length = _read_u16(f, self.endian)
            else:
                # Implicit VR: no VR field, length is always 32-bit
                vr = None
                length = _read_u32(f, self.endian)

            value = None
            if length == 0xFFFFFFFF:  # undefined length (SQ usually), skip
                # For our purposes, skip sequences entirely
                # (we don't need to recurse for PixelData)
                # Find next tag using brute force: extremely coarse fallback.
                break

            # PixelData block
            if is_pixel_data:
                self.pixel_data = f.read(length)
                self.pixel_data_length = length
                break  # PixelData is usually last
            else:
                valbytes = f.read(length)
                self.raw_tags[tag_tuple] = (vr, valbytes)
                self._store_metadata(tag_tuple, vr, valbytes)

        return self._finalize()

    # --------------------------------------------------------
    # Metadata extraction — store useful fields as human-readable
    # --------------------------------------------------------

    def _store_metadata(self, tag, vr, valbytes):
        group, element = tag

        def to_str(b):
            try:
                return b.decode().strip("\0 ").replace("\r", "").replace("\n", "")
            except:
                return str(b)

        # ---- TEXT / STRING FIELDS (various VRs) ----
        if tag == (0x0010, 0x0010):  # PatientName
            self.metadata["PatientName"] = to_str(valbytes)

        elif tag == (0x0010, 0x0020):  # PatientID
            self.metadata["PatientID"] = to_str(valbytes)

        elif tag == (0x0010, 0x0030):  # PatientBirthDate
            self.metadata["PatientBirthDate"] = to_str(valbytes)

        elif tag == (0x0010, 0x0040):  # PatientSex
            self.metadata["PatientSex"] = to_str(valbytes)

        elif tag == (0x0008, 0x0050):  # AccessionNumber
            self.metadata["AccessionNumber"] = to_str(valbytes)

        elif tag == (0x0008, 0x0020):  # StudyDate
            self.metadata["StudyDate"] = to_str(valbytes)

        elif tag == (0x0008, 0x0030):  # StudyTime
            self.metadata["StudyTime"] = to_str(valbytes)

        elif tag == (0x0008, 0x0060):  # Modality
            self.metadata["Modality"] = to_str(valbytes)

        elif tag == (0x0008, 0x1030):  # StudyDescription
            self.metadata["StudyDescription"] = to_str(valbytes)

        elif tag == (0x0008, 0x103E):  # SeriesDescription
            self.metadata["SeriesDescription"] = to_str(valbytes)

        elif tag == (0x0020, 0x000D):  # StudyInstanceUID
            self.metadata["StudyInstanceUID"] = to_str(valbytes)

        elif tag == (0x0020, 0x000E):  # SeriesInstanceUID
            self.metadata["SeriesInstanceUID"] = to_str(valbytes)

        elif tag == (0x0020, 0x0013):  # InstanceNumber (IS)
            self.metadata["InstanceNumber"] = to_str(valbytes)

        # ---- NUMERIC FIELDS (VR = US, binary unsigned short) ----
        elif tag == (0x0028, 0x0010):  # Rows (US)
            self.metadata["Rows"] = struct.unpack(self.endian + "H", valbytes)[0]

        elif tag == (0x0028, 0x0011):  # Columns (US)
            self.metadata["Columns"] = struct.unpack(self.endian + "H", valbytes)[0]

        elif tag == (0x0028, 0x0100):  # BitsAllocated (US)
            self.metadata["BitsAllocated"] = struct.unpack(self.endian + "H", valbytes)[0]

        elif tag == (0x0028, 0x0101):  # BitsStored (US)
            self.metadata["BitsStored"] = struct.unpack(self.endian + "H", valbytes)[0]

        elif tag == (0x0028, 0x0102):  # HighBit (US)
            self.metadata["HighBit"] = struct.unpack(self.endian + "H", valbytes)[0]

        elif tag == (0x0028, 0x0103):  # PixelRepresentation (US)
            self.metadata["PixelRepresentation"] = struct.unpack(self.endian + "H", valbytes)[0]

        # ---- MIXED / TEXT NUMERIC FIELDS (DS/IS) ----
        elif tag == (0x0028, 0x0030):  # PixelSpacing (DS)
            s = to_str(valbytes)
            parts = s.split("\\")
            if len(parts) == 2:
                try:
                    self.metadata["PixelSpacing"] = (float(parts[0]), float(parts[1]))
                except:
                    self.metadata["PixelSpacing"] = s

        elif tag == (0x0028, 0x1050):  # WindowCenter (DS)
            self.metadata["WindowCenter"] = _parse_float_sequence(to_str(valbytes))

        elif tag == (0x0028, 0x1051):  # WindowWidth (DS)
            self.metadata["WindowWidth"] = _parse_float_sequence(to_str(valbytes))

        elif tag == (0x0028, 0x0008):  # NumberOfFrames (IS)
            try:
                self.metadata["NumberOfFrames"] = int(to_str(valbytes))
            except:
                pass

    # --------------------------------------------------------
    # Finalize: decode pixel data into frames
    # --------------------------------------------------------

    def _finalize(self):
        if self.pixel_data is None:
            return {
                "metadata": self.metadata,
                "raw_tags": self.raw_tags,
                "frames": []
            }

        # Extract required metadata for decoding
        H = self.metadata.get("Rows")
        W = self.metadata.get("Columns")
        if not H or not W:
            raise ValueError("Cannot decode PixelData: missing Rows/Columns")

        frames = int(self.metadata.get("NumberOfFrames", 1))
        bits_alloc = int(self.metadata.get("BitsAllocated", 16))
        bits_stored = int(self.metadata.get("BitsStored", bits_alloc))
        high_bit = int(self.metadata.get("HighBit", bits_stored - 1))
        signed = bool(self.metadata.get("PixelRepresentation", 0))

        # Decode raw pixel bytes to array
        arr = decode_pixels(self.pixel_data, H, W, frames,
                            bits_alloc, bits_stored, high_bit, signed)

        return {
            "metadata": self.metadata,
            "raw_tags": self.raw_tags,
            "frames": arr
        }


# ------------------------------------------------------------
# Helper: parse DS/IS multi-valued float fields
# ------------------------------------------------------------

def _parse_float_sequence(s):
    parts = s.split("\\")
    vals = []
    for p in parts:
        try:
            vals.append(float(p))
        except:
            pass
    return vals if len(vals) != 1 else vals[0]


# ------------------------------------------------------------
# Pixel Decoding
# ------------------------------------------------------------

def decode_pixels(pixel_bytes, H, W, F, bits_alloc, bits_stored, high_bit, signed):
    """
    Decode uncompressed pixel bytes into a list of frames, each a 2D NumPy array.
    Supports:
        - bits_alloc: 8, 16, 32
        - signed/unsigned
        - 12-bit packed inside 16-bit
        - multiple frames
    """
    n_pixels = H * W * F

    # -------------------------------
    # Allocate base array
    # -------------------------------
    if bits_alloc == 8:
        dtype = np.int8 if signed else np.uint8
    elif bits_alloc == 16:
        dtype = np.int16 if signed else np.uint16
    elif bits_alloc == 32:
        dtype = np.float32
    else:
        raise ValueError(f"Unsupported BitsAllocated: {bits_alloc}")

    # length sanity
    needed = n_pixels * (bits_alloc // 8)
    if len(pixel_bytes) < needed:
        raise ValueError("PixelData shorter than expected for given dimensions")

    arr = np.frombuffer(pixel_bytes[:needed], dtype=dtype)

    # -------------------------------
    # If bits_stored < bits_alloc, apply mask/shift
    # -------------------------------
    if bits_alloc == 16 and bits_stored == 12:
        # 12-bit unpack: typical CT encoding: values stored in lower bits
        mask = (1 << bits_stored) - 1
        arr = arr & mask
        arr = arr.astype(np.int16 if signed else np.uint16)

    elif bits_stored < bits_alloc:
        mask = (1 << bits_stored) - 1
        # shift right so high_bit becomes MSB
        shift = bits_alloc - bits_stored
        arr = (arr >> shift) & mask
        arr = arr.astype(np.int16 if signed else np.uint16)

    # -------------------------------
    # Reshape into frames
    # -------------------------------
    frames = arr.reshape(F, H, W)
    return [frames[i].astype(np.float32) for i in range(F)]


# ------------------------------------------------------------
# High-level API
# ------------------------------------------------------------

def load_dicom_any(input_obj):
    """
    Loads a DICOM from:
        - path (str)
        - bytes
        - file-like
    Uses pydicom if available, else the minimal parser.
    Returns the canonical dict with:
        { "metadata": ..., "raw_tags": ..., "frames": [...] }
    """

    # ---------------------------------------
    # pydicom fallback
    # ---------------------------------------
    if HAVE_PYDICOM:
        try:
            ds = pydicom.dcmread(input_obj)
            return _load_with_pydicom(ds)
        except Exception:
            pass  # fall back

    # ---------------------------------------
    # Minimal parser
    # ---------------------------------------
    parser = MinimalDicomParser(input_obj)
    return parser.parse()


# ------------------------------------------------------------
# Pydicom-based loader
# ------------------------------------------------------------

def _load_with_pydicom(ds):
    """Use pydicom to extract metadata + pixel data."""
    metadata = {}
    raw_tags = {}

    # Extract metadata
    for elem in ds:
        tag = (elem.tag.group, elem.tag.element)
        raw_val = elem.value

        # Save raw tag representation for popup
        try:
            raw_bytes = raw_val if isinstance(raw_val, bytes) else str(raw_val).encode()
        except:
            raw_bytes = b""
        raw_tags[tag] = (elem.VR, raw_bytes)

        # Human-readable metadata extraction (same fields as minimal parser)
        name = elem.keyword
        if name:
            val = elem.value
            if isinstance(val, (str, int, float)):
                metadata[name] = val
            elif isinstance(val, (list, tuple)):
                metadata[name] = val

    # Extract pixel data (pydicom handles compression if available)
    if hasattr(ds, "pixel_array"):
        pix = ds.pixel_array.astype(np.float32)
        if pix.ndim == 2:
            frames = [pix]
        elif pix.ndim == 3:
            # multi-frame (F, H, W)
            frames = [pix[i].astype(np.float32) for i in range(pix.shape[0])]
        else:
            raise ValueError("Unsupported pixel_array shape")
    else:
        frames = []

    return {
        "metadata": metadata,
        "raw_tags": raw_tags,
        "frames": frames
    }


# ============================================================
# DICOM NODE TREE CONVERSION
# ============================================================

def dicom_to_node_tree(parsed):
    """
    Convert output of the DICOM loader into a Node tree suitable
    for the existing curses viewer.

    parsed: {
        "metadata": dict,
        "raw_tags": { (group,element): (vr, bytes) },
        "frames": [np.ndarray, ...]
    }
    """

    # --- METADATA SUBTREE -----------------------------------
    meta_children = []
    for key, val in parsed["metadata"].items():
        if isinstance(val, (int, float, str)):
            meta_children.append(Node(key, "scalar",
                                      data_loader=lambda v=val: v))
        elif isinstance(val, (list, tuple)):
            meta_children.append(Node(key, "array_or_list",
                                      data_loader=lambda v=val: v))
        else:
            # fallback
            meta_children.append(Node(key, type(val).__name__,
                                      data_loader=lambda v=val: v))

    metadata_node = Node("metadata", "group", children=meta_children)


    # --- RAW TAGS SUBTREE ------------------------------------
    tag_children = []
    for (g, e), (vr, raw) in sorted(parsed["raw_tags"].items()):
        tag_name = f"({g:04X},{e:04X})"
        tag_children.append(
            Node(tag_name, "raw_tag",
                 children=[
                     Node("VR", "scalar",
                          data_loader=lambda vr=vr: vr),
                     Node("Bytes", "array",
                          shape=(len(raw),),
                          data_loader=lambda raw=raw: np.frombuffer(raw, dtype=np.uint8))
                 ])
        )

    raw_tags_node = Node("raw_tags", "group", children=tag_children)


    # --- FRAMES SUBTREE --------------------------------------
    frame_nodes = []
    for i, frame in enumerate(parsed["frames"]):
        frame_nodes.append(
            Node(f"frame_{i:03d}",
                 "array",
                 shape=frame.shape,
                 dtype=str(frame.dtype),
                 data_loader=lambda fr=frame: fr)
        )

    frames_node = Node("frames", "group", children=frame_nodes)


    # --- ROOT NODE -------------------------------------------
    root = Node("(root)", "dicom_root",
                children=[metadata_node, raw_tags_node, frames_node])

    # ensure parent pointers exist
    assign_parents(root)
    return root

# ============================================================
#  METADATA POPUP UI
# ============================================================

def render_metadata_list(parsed, human_friendly=True):
    """
    Converts parsed["metadata"] and parsed["raw_tags"] into a list
    of text lines suitable for a scrollable popup.

    human_friendly=True  ->  "PatientName: Alice Jones"
    human_friendly=False ->  "(0010,0010) PN  Alice Jones"
    """
    lines = []

    # --------------------------
    # Human-readable metadata
    # --------------------------
    if human_friendly:
        lines.append("== Human-readable metadata ==")
        for k, v in parsed["metadata"].items():
            lines.append(f"{k}: {v}")
        lines.append("")

    # --------------------------
    # Raw DICOM tags
    # --------------------------
    lines.append("== Raw DICOM Tags ==")
    for (g, e), (vr, raw) in sorted(parsed["raw_tags"].items()):
        tag = f"({g:04X},{e:04X})"
        if human_friendly:
            # Try: see if metadata contains a human version
            pretty_val = None
            key = None
            # many DICOM fields map to keywords; here we do minimal search
            # since parsed["metadata"] is already human keys, we skip mapping.
            val_str = f"{len(raw)} bytes"
            lines.append(f"{tag}  VR={vr}  {val_str}")
        else:
            # full raw dump
            preview = raw[:16]
            hex_bytes = " ".join(f"{b:02X}" for b in preview)
            if len(raw) > 16:
                hex_bytes += " ..."
            lines.append(f"{tag}  {vr}  [{hex_bytes}]")

    return lines


def metadata_popup(stdscr, parsed):
    """
    Scrollable popup showing DICOM metadata.
    Controls:
        ↑/↓           scroll
        PgUp/PgDn     jump
        t             toggle human/raw mode
        q or Esc      exit
    """
    curses.curs_set(0)
    human = True
    scroll = 0

    while True:
        stdscr.clear()
        h, w = stdscr.getmaxyx()

        # Build visible metadata text
        lines = render_metadata_list(parsed, human)
        total = len(lines)

        # Clip scroll
        scroll = max(0, min(scroll, total - (h - 3)))

        # Draw border
        for x in range(w):
            stdscr.addch(0, x, "-")
            stdscr.addch(h-2, x, "-")
        for y in range(h-1):
            stdscr.addch(y, 0, "|")
            stdscr.addch(y, w-1, "|")
        stdscr.addstr(0, 2, " Metadata ")

        # Draw lines
        visible_h = h - 3
        for i in range(visible_h):
            idx = scroll + i
            if idx < total:
                txt = lines[idx]
                stdscr.addnstr(1 + i, 2, txt, w - 4)

        # Status
        mode = "human" if human else "raw"
        status = f"[m:toggle raw/human t:{mode}]  q:close"
        stdscr.addnstr(h-1, 1, status, w - 2)

        stdscr.refresh()

        key = stdscr.getch()

        # Exit
        if key in (ord('q'), 27):  # Esc
            return

        # Scroll
        elif key == curses.KEY_UP:
            scroll -= 1
        elif key == curses.KEY_DOWN:
            scroll += 1
        elif key == curses.KEY_PPAGE:
            scroll -= visible_h
        elif key == curses.KEY_NPAGE:
            scroll += visible_h

        # Toggle mode
        elif key == ord('t'):
            human = not human
            scroll = 0


# ============================================================
#  FULLSCREEN DICOM VIEWER (CURSES)
# ============================================================

def apply_window_level(frame, window, level):
    """
    frame: 2D numpy array (dtype float32 or float64 allowed)
    window: window width
    level: window level
    Returns float array in [0, 1].
    """
   
    lo = level - window / 2
    hi = level + window / 2
    out = (frame - lo) / (hi - lo)
    return np.clip(out, 0, 1)


def autofit_camera(cam, frame_h, frame_w, screen_h, screen_w):
    """
    Best-fit the camera so the entire frame is visible.
    """
    # Fit height and width:
    zoom_h = frame_h / max(1, screen_h)
    zoom_w = frame_w / max(1, screen_w)
    cam.zoom = max(zoom_h, zoom_w)

    # Center
    cam.ox = (frame_w - screen_w * cam.zoom) / 2
    cam.oy = (frame_h - screen_h * cam.zoom) / 2


def help_popup(stdscr):
    curses.curs_set(0)
    scroll = 0

    help_lines = [
        "== DICOM Viewer Controls ==",
        "",
        "Arrows : Pan image",
        "+ / - : Zoom in / out",
        "[ / ] : Previous / next frame",
        "w / W : Window width  (narrower / wider)",
        "l / L : Window level  (lower / higher)",
        "d     : Toggle dithering",
        "a     : Autofit to screen",
        "m     : Metadata popup",
        "S     : save slice as PGM",
        "h     : This help screen",
        "q     : Quit viewer",
        "",
        "Press q or Esc to close this help."
    ]

    while True:
        stdscr.clear()
        h, w = stdscr.getmaxyx()

        # Draw border
        for x in range(w):
            stdscr.addch(0, x, "-")
            stdscr.addch(h-2, x, "-")
        for y in range(h-1):
            stdscr.addch(y, 0, "|")
            stdscr.addch(y, w-1, "|")

        stdscr.addstr(0, 2, " Help ")

        visible_h = h - 3
        total = len(help_lines)

        # clamp scroll
        scroll = max(0, min(scroll, total - visible_h))

        # draw lines
        for i in range(visible_h):
            idx = scroll + i
            if idx < total:
                stdscr.addnstr(1 + i, 2, help_lines[idx], w - 4)

        stdscr.refresh()
        key = stdscr.getch()

        if key in (ord('q'), 27):  # Esc or q
            return
        elif key == curses.KEY_UP:
            scroll -= 1
        elif key == curses.KEY_DOWN:
            scroll += 1


def export_slice_ppm(frame, window, level, path):
    """
    Save the given frame (2D numpy array) as an 8-bit grayscale PPM.
    No external libraries required.
    """
    # Apply window/level to [0,1]
    wl = apply_window_level(frame, window, level)
    img = (wl * 255).clip(0, 255).astype(np.uint8)

    h, w = img.shape

    with open(path, "wb") as f:
        # PPM header
        f.write(f"P6\n{w} {h}\n255\n".encode("ascii"))

        # Convert grayscale → RGB triplets
        rgb = np.repeat(img[:, :, None], 3, axis=2)
        f.write(rgb.tobytes())


def export_slice_pgm(frame, window, level, path):
    """
    Save a frame as 8-bit PGM (grayscale).
    No external libraries required.
    """
    wl = apply_window_level(frame, window, level)
    img = (wl * 255).clip(0, 255).astype(np.uint8)
    h, w = img.shape

    with open(path, "wb") as f:
        f.write(f"P5\n{w} {h}\n255\n".encode("ascii"))
        f.write(img.tobytes())


def dicom_frame_viewer(stdscr, parsed):
    """
    Interactive fullscreen DICOM viewer.

    parsed: the dictionary produced by the DICOM loader:
        {
            "metadata": {...},
            "raw_tags": {...},
            "frames": [np.ndarray, ...]
        }

    Controls:
        arrows      pan
        + / -       zoom in/out
        [ / ]       previous/next slice (multi-frame only)
        w/W         adjust window width
        l/L         adjust window level
        d           toggle dithering
        m           open metadata popup
        a           autofit
        S           save slice as PGM
        q           quit
    """
    curses.curs_set(0)

    frames = parsed["frames"]
    nframes = len(frames)
    frame_index = 0

    # Determine initial window/level:
    lo = float(np.min(frames[0]))
    hi = float(np.max(frames[0]))
    window = hi - lo if hi != lo else 1.0
    level = (hi + lo) / 2

    # Camera
    cam = Camera()

    # Viewer settings
    dither_enabled = False

    # Pan and zoom increments
    PAN_STEP = 10
    ZOOM_STEP = 1.05

    # Autofit
    h0, w0 = frames[0].shape

    ch, cw = stdscr.getmaxyx()
    ch -= 1  # leave space for status bar

    autofit_camera(cam, h0, w0, ch, cw)

    while True:
        stdscr.clear()
        h, w = stdscr.getmaxyx()
        h -= 1  # status bar row

        frame = frames[frame_index]
        fr_h, fr_w = frame.shape

        # 1. Window/Level apply
        wl = apply_window_level(frame, window, level)

        # 2. Extract region through camera
        region = extract_view(wl, cam, h, w)

        # 3. Convert to ASCII
        ascii_img = gray_to_ascii(region, dither=dither_enabled)

        # 4. Render ASCII image
        for y in range(h):
            row = ascii_img[y]
            line = "".join(row)
            stdscr.addnstr(y, 0, line, w)

        # 5. Status bar
        bar = (
            f"frame {frame_index+1}/{nframes}  "
            f"w={window:.1f} l={level:.1f}  "
            f"zoom={cam.zoom:.2f}  "
            f"ox={cam.ox:.1f} oy={cam.oy:.1f}  "
            f"dither={dither_enabled}"
            f"  h (HELP)"
        )
        stdscr.addnstr(h, 0, bar, w)

        stdscr.refresh()

        # 6. Handle keys
        key = stdscr.getch()

        # Quit
        if key == ord('q'):
            break

        # Pan
        elif key == curses.KEY_UP:
            cam.pan(0, -PAN_STEP * cam.zoom)
        elif key == curses.KEY_DOWN:
            cam.pan(0, PAN_STEP * cam.zoom)
        elif key == curses.KEY_LEFT:
            cam.pan(-PAN_STEP * cam.zoom, 0)
        elif key == curses.KEY_RIGHT:
            cam.pan(PAN_STEP * cam.zoom, 0)

        # Zoom
        elif key == ord('+'):
            cam.zoom_at(ZOOM_STEP, w//2, h//2)
        elif key == ord('-'):
            cam.zoom_at(1/ZOOM_STEP, w//2, h//2)

        # Window/Level
        elif key == ord('w'):    # narrower window
            window = max(1, window * 0.9)
        elif key == ord('W'):    # wider window
            window *= 1.1
        elif key == ord('l'):    # lower level
            level -= 5
        elif key == ord('L'):    # higher level
            level += 5

        # Dithering toggle
        elif key == ord('d'):
            dither_enabled = not dither_enabled

        # Autofit
        elif key == ord('a'):
            autofit_camera(cam, fr_h, fr_w, h, w)

        # Metadata popup
        # Metadata popup
        elif key == ord('m'):
            metadata_popup(stdscr, parsed)

        # Help popup
        elif key == ord('h'):
            help_popup(stdscr)

        elif key == ord('S'):
            name = (
                parsed["metadata"].get("PatientID")
                or parsed["metadata"].get("PatientName")
                or "dicom"
            )

            out_path = f"{name}_slice_{frame_index+1:03d}.pgm"

            try:
                export_slice_pgm(frame, window, level, out_path)
                msg = f"Exported {out_path}"
            except Exception as e:
                msg = f"Export failed: {e}"

            # Recompute size
            H, W = stdscr.getmaxyx()
            status_row = H - 2     # always at least the penultimate row ;)

            stdscr.addnstr(status_row, 0, msg.ljust(W), W)
            stdscr.refresh()
            curses.napms(800)


        # Slice scroll
        elif key == ord('['):
            if frame_index > 0:
                frame_index -= 1
        elif key == ord(']'):
            if frame_index < nframes - 1:
                frame_index += 1


def load_dicom_bytes(data):
    """
    Wrapper used by load_dicom() to load DICOM from a raw bytes object.
    """
    return load_dicom_any(data)

# ============================================================
# FILE i/o
# ============================================================

def load_dicom(source):
    """
    Unified entrypoint to load a DICOM file.

    source may be:
        - A string: a filesystem path
        - A bytes object: raw DICOM bytes
        - A file-like object with .read()

    Returns:
        parsed = {
            "metadata": dict,
            "raw_tags": { (group,element): (vr, rawbytes) },
            "frames": [2D np.ndarray, ...]
        }
    """

    # 1. Normalize input to bytes
    if isinstance(source, str):
        # assume filesystem path
        with open(source, "rb") as f:
            data = f.read()
    elif isinstance(source, bytes):
        data = source
    elif hasattr(source, "read"):
        data = source.read()
        if not isinstance(data, bytes):
            raise TypeError("file-like object must return bytes from read()")
    else:
        raise TypeError("load_dicom: unsupported source type")

    # 2. Parse DICOM using Section 2 parser
    parsed = load_dicom_bytes(data)

    # 3. Validate result
    if "frames" not in parsed or len(parsed["frames"]) == 0:
        raise ValueError("DICOM contains no pixel data or failed to decode.")

    return parsed


def load_dicom_into_nodes(source):
    """
    Convenience wrapper:
        - load DICOM
        - convert to Node tree (Section 3)
        - wrap in HierarchicalFile

    Returns:
        HierarchicalFile instance
   """
    parsed = load_dicom(source)
    root = dicom_to_node_tree(parsed)
    return HierarchicalFile(root), parsed

# ============================================================
# delver integration..
# ============================================================

def delver_dicom_viewer(ctx, source):
    try:
        parsed = load_dicom(source)
    except Exception as e:
        raise RuntimeError(f"DICOM load failed: {e}") from e

    curses.wrapper(dicom_frame_viewer, parsed)
    return ctx


def main():
    """
    Standalone command-line entry point.

    Usage:
        python dicom_viewer.py file.dcm
    """
    import argparse

    ap = argparse.ArgumentParser(description="ASCII DICOM Viewer (curses)")
    ap.add_argument("path", help="Path to DICOM file")
    args = ap.parse_args()

    try:
        parsed = load_dicom(args.path)
    except Exception as e:
        print(f"Failed to load DICOM: {e}")
        sys.exit(1)

    curses.wrapper(dicom_frame_viewer, parsed)


if __name__ == "__main__":
    main()
