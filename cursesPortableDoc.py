#!/usr/bin/env python3
import re
import zlib
import numpy as np
from typing import List, Tuple, Any, Optional

import sys
from io import BytesIO

# ============================================================
# Basic Structures
# ============================================================

class PDFError(Exception):
    pass

class PDFObjectRef:
    def __init__(self, objnum, gennum):
        self.objnum = objnum
        self.gennum = gennum
    def __repr__(self):
        return f"{self.objnum} {self.gennum} R"


# ============================================================
# Tokenizer
# ============================================================

_whitespace = b" \t\r\n\x0c\x00"
_delims = b"()<>[]{}/%"

def is_white(c):
    return c in _whitespace

def is_delim(c):
    return c in _delims

class Tokenizer:
    def __init__(self, data):
        self.data = data
        self.len = len(data)
        self.pos = 0

    def skip_ws(self):
        while self.pos < self.len and self.data[self.pos] in _whitespace:
            self.pos += 1

    def next_token(self):
        self.skip_ws()
        if self.pos >= self.len:
            return None

        c = self.data[self.pos]

        # Comment
        if c == ord('%'):
            while self.pos < self.len and self.data[self.pos] not in b"\r\n":
                self.pos += 1
            return self.next_token()

        # Name
        if c == ord('/'):
            return self.read_name()

        # String
        if c == ord('('):
            return self.read_string()

        # Hex string
        if c == ord('<'):
            # Could be dict << or hex string <...>
            if self.pos + 1 < self.len and self.data[self.pos+1] == ord('<'):
                self.pos += 2
                return b'<<'
            return self.read_hex_string()

        if c == ord('>'):
            if self.pos + 1 < self.len and self.data[self.pos+1] == ord('>'):
                self.pos += 2
                return b'>>'

        # Array
        if c == ord('['):
            self.pos += 1
            return b'['
        if c == ord(']'):
            self.pos += 1
            return b']'

        # Number, keyword, operator
        return self.read_word()

    def read_word(self):
        start = self.pos
        while self.pos < self.len and not is_white(self.data[self.pos]) and not is_delim(self.data[self.pos]):
            self.pos += 1
        return self.data[start:self.pos]

    def read_name(self):
        start = self.pos
        self.pos += 1
        while self.pos < self.len and not is_white(self.data[self.pos]) and not is_delim(self.data[self.pos]):
            self.pos += 1
        return self.data[start:self.pos]

    def read_string(self):
        result = []
        self.pos += 1
        depth = 1
        while self.pos < self.len:
            c = self.data[self.pos]
            if c == ord('('):
                depth += 1
                result.append(chr(c))
            elif c == ord(')'):
                depth -= 1
                if depth == 0:
                    self.pos += 1
                    break
                result.append(')')
            elif c == ord('\\'):
                self.pos += 1
                if self.pos < self.len:
                    result.append(chr(self.data[self.pos]))
            else:
                result.append(chr(c))
            self.pos += 1
        return "".join(result).encode("latin1")

    def read_hex_string(self):
        self.pos += 1
        start = self.pos
        while self.pos < self.len and self.data[self.pos] != ord('>'):
            self.pos += 1
        hexstr = self.data[start:self.pos].strip().replace(b" ", b"")
        self.pos += 1
        try:
            return bytes.fromhex(hexstr.decode())
        except:
            return b""


# ============================================================
# PDF Parser Proper
# ============================================================

class PDFParser:
    def __init__(self, path):
        with open(path, "rb") as f:
            self.data = f.read()

        self.objects = {}
        self.xref = {}
        self.trailer = {}
        self.parse()

    # --------------------------------------------------------
    # Top-Level Parse
    # --------------------------------------------------------

    def parse(self):
        self.find_xref()

        if self.xref:
            # Load trailer from parsed xref
            pass
        else:
            # Fallback: scan for objects if no xref (broken PDFs)
            self.scan_objects()

    def find_xref(self):
        pos = self.data.rfind(b"startxref")
        if pos < 0:
            return

        pos += len("startxref")
        end = self.data.find(b"\n", pos)
        xref_pos = int(self.data[pos:end].strip())

        if self.data[xref_pos:xref_pos+4] == b"xref":
            self.parse_xref_table(xref_pos)
        else:
            # Might be xref stream
            self.parse_xref_stream(xref_pos)

    # --------------------------------------------------------
    # Classic Xref Table
    # --------------------------------------------------------

    def parse_xref_table(self, pos):
        # Skip "xref\n"
        end = self.data.find(b"\n", pos)
        pos = end + 1

        while True:
            line_end = self.data.find(b"\n", pos)
            if line_end < 0:
                break
            line = self.data[pos:line_end].strip()
            pos = line_end + 1

            if line == b"trailer":
                self.trailer = self.parse_object_at(pos)
                break

            # xref subsection: "start count"
            m = re.match(rb"(\d+)\s+(\d+)", line)
            if not m:
                break
            start, count = map(int, m.groups())

            for i in range(count):
                entry = self.data[pos:pos+20]
                pos += 20

                offset = int(entry[:10])
                gen = int(entry[11:16])
                if entry[17:18] == b"n":
                    self.xref[start+i] = (offset, gen)

    # --------------------------------------------------------
    # Xref Stream (cross-reference stored in object stream)
    # --------------------------------------------------------

    def parse_xref_stream(self, offset):
        # Read object dict first
        obj, endpos = self.parse_indirect_object(offset)
        if not isinstance(obj, dict):
            return

        stream_data = self.get_stream_data(obj)
        # Decode according to /Filter if needed
        if obj.get(b"/Filter") == b"/FlateDecode":
            stream_data = zlib.decompress(stream_data)

        W = obj.get(b"/W")
        Index = obj.get(b"/Index", [0, obj.get(b"/Size", 0)])

        w0, w1, w2 = W
        p = 0
        for i in range(0, len(Index), 2):
            start = Index[i]
            count = Index[i+1]

            for j in range(start, start+count):
                t = int.from_bytes(stream_data[p:p+w0], "big") if w0 else 1
                p += w0
                f = int.from_bytes(stream_data[p:p+w1], "big") if w1 else 0
                p += w1
                g = int.from_bytes(stream_data[p:p+w2], "big") if w2 else 0
                p += w2

                if t == 1:
                    self.xref[j] = (f, g)

        # Trailer is object dict itself
        self.trailer = obj

    # --------------------------------------------------------
    # Object Parsing (core)
    # --------------------------------------------------------

    def parse_indirect_object(self, pos):
        # Expect:  "objnum gennum obj"
        m = re.match(rb"(\d+)\s+(\d+)\s+obj", self.data[pos:pos+30])
        if not m:
            raise PDFError("Invalid object header")

        objnum, gennum = map(int, m.groups())
        pos += m.end()

        parser = Parser(self.data, pos)
        obj = parser.parse_object()

        # Handle stream
        if isinstance(obj, dict) and parser.match(b"stream"):
            parser.consume_eol()
            stream_start = parser.pos

            # length
            length = obj.get(b"/Length")
            if isinstance(length, PDFObjectRef):
                length = self.resolve(length)

            if not isinstance(length, int):
                raise PDFError("Stream with unknown length")

            stream_data = self.data[stream_start:stream_start+length]
            parser.pos = stream_start + length

            # Must read endstream
            parser.match(b"endstream")
            return obj, parser.pos, stream_data

        parser.match(b"endobj")
        return obj, parser.pos

    def parse_object_at(self, pos):
        parser = Parser(self.data, pos)
        return parser.parse_object()

    # --------------------------------------------------------
    # Object Resolution
    # --------------------------------------------------------

    def resolve(self, val):
        if isinstance(val, PDFObjectRef):
            if val.objnum in self.objects:
                return self.objects[val.objnum]
            # Load object from xref
            offset, gen = self.xref[val.objnum]
            obj, _ = self.parse_indirect_object(offset)
            self.objects[val.objnum] = obj
            return obj

        if isinstance(val, list):
            return [self.resolve(x) for x in val]

        if isinstance(val, dict):
            return {k: self.resolve(v) for k, v in val.items()}

        return val

    # --------------------------------------------------------
    # Stream Data Extraction
    # --------------------------------------------------------

    def get_stream_data(self, obj):
        # Caller provides full stream info
        if b"__stream__" in obj:
            return obj[b"__stream__"]

        # If object has already been parsed with stream
        return obj.get(b"__stream__", b"")

    # --------------------------------------------------------
    # Page Extraction API
    # --------------------------------------------------------

    def load_page(self, index):
        catalog = self.resolve(self.trailer.get(b"/Root"))
        pages = self.resolve(catalog[b"/Pages"])
        kids = pages[b"/Kids"]

        if index >= len(kids):
            raise PDFError("Page index out of range")

        page = self.resolve(kids[index])
        resources = self.resolve(page.get(b"/Resources", {}))
        contents = page.get(b"/Contents")

        # Extract content streams
        if isinstance(contents, list):
            streams = []
            for c in contents:
                obj = self.resolve(c)
                data = self.get_stream_data(obj)
                data = self.decode_stream(obj, data)
                streams.append(data)
        else:
            obj = self.resolve(contents)
            data = self.get_stream_data(obj)
            streams = [self.decode_stream(obj, data)]

        # Mediabox
        med = page.get(b"/MediaBox", [0, 0, 595, 842])
        x0, y0, x1, y1 = map(float, self.resolve(med))

        # Rotation
        rot = self.resolve(page.get(b"/Rotate", 0))

        return {
            "contents": streams,
            "resources": resources,
            "mediabox": (x0, y0, x1, y1),
            "rotate": int(rot)
        }

    # --------------------------------------------------------
    # Filter Decoding
    # --------------------------------------------------------

    def decode_stream(self, obj, data):
        flt = obj.get(b"/Filter")
        if flt is None:
            return data

        # Single filter or list
        if isinstance(flt, list):
            filters = flt
        else:
            filters = [flt]

        for f in filters:
            if f == b"/FlateDecode":
                data = zlib.decompress(data)

            elif f == b"/ASCIIHexDecode":
                data = bytes.fromhex(data.strip().replace(b">", b"").decode())

            elif f == b"/ASCII85Decode":
                data = self.decode_ascii85(data)

            elif f == b"/DCTDecode":
                # JPEG passthrough: leave raw bytes, the renderer will decode
                pass

            else:
                # Unsupported; return raw for now
                return data

        return data

    def decode_ascii85(self, data):
        out = bytearray()
        group = []
        i = 0
        while i < len(data):
            c = data[i]
            i += 1
            if c == ord('z'):
                out.extend(b"\x00\x00\x00\x00")
                continue
            if c == ord('~'):
                break
            if chr(c).isspace():
                continue
            group.append(c)
            if len(group) == 5:
                num = 0
                for g in group:
                    num = num * 85 + (g - 33)
                out.extend(struct.pack(">I", num))
                group = []
        if group:
            # partial group
            padding = 5 - len(group)
            group.extend([ord('u')] * padding)
            num = 0
            for g in group:
                num = num * 85 + (g - 33)
            tmp = struct.pack(">I", num)
            out.extend(tmp[:len(group)-1])
        return bytes(out)


# ============================================================
# Low-level Object Parser (numbers, arrays, dicts)
# ============================================================

class Parser:
    def __init__(self, data, pos):
        self.data = data
        self.pos = pos
        self.len = len(data)
        self.tok = Tokenizer(data[pos:])

    def parse_object(self):
        tok = self.tok.next_token()
        if tok is None:
            return None

        # Null, booleans
        if tok == b"null":
            return None
        if tok == b"true":
            return True
        if tok == b"false":
            return False

        # Number
        if re.match(rb"^[+-]?\d+(\.\d+)?$", tok):
            if b"." in tok:
                return float(tok)
            return int(tok)

        # String
        if b"(" in tok and b")" in tok:
            return tok

        # Hex string
        if isinstance(tok, bytes) and len(tok) > 0 and tok[0] not in b"/<[(+-0123456789":
            return tok

        # Name
        if tok.startswith(b"/"):
            return tok

        # Array
        if tok == b"[":
            arr = []
            while True:
                t = self.tok.next_token()
                if t == b"]":
                    break
                if t is None:
                    break
                arr.append(self.parse_literal(t))
            return arr

        # Dictionary
        if tok == b"<<":
            d = {}
            while True:
                k = self.tok.next_token()
                if k == b">>":
                    break
                v = self.parse_object()
                d[k] = v
            return d

        # Indirect reference:  "obj gen R"
        if re.match(rb"^\d+$", tok):
            n = int(tok)
            g = int(self.tok.next_token())
            R = self.tok.next_token()
            if R != b"R":
                raise PDFError("Invalid ref")
            return PDFObjectRef(n, g)

        # Literal/keyword fallback
        return tok

    def parse_literal(self, tok):
        if tok is None:
            return None

        if tok.startswith(b"/"):
            return tok

        if tok == b"<<":
            return self.parse_object()

        if tok == b"[":
            arr = []
            while True:
                t = self.tok.next_token()
                if t == b"]":
                    break
                arr.append(self.parse_literal(t))
            return arr

        if re.match(rb"^[+-]?\d+(\.\d+)?$", tok):
            if b"." in tok:
                return float(tok)
            return int(tok)

        return tok

    def match(self, word):
        tok = self.tok.next_token()
        if tok != word:
            raise PDFError(f"Expected {word}, got {tok}")
        return True

    def consume_eol(self):
        # Skip until newline
        while self.tok.pos < self.tok.len and self.tok.data[self.tok.pos] not in b"\r\n":
            self.tok.pos += 1
        while self.tok.pos < self.tok.len and self.tok.data[self.tok.pos] in b"\r\n":
            self.tok.pos += 1


# ============================================================
# Primitive Representation
# ============================================================

class Primitive:
    def __init__(self, kind, points=None, color=None, text=None,
                 baseline=None, height=None, image=None, width=None,
                 transform=None, line_width=None):
        self.kind = kind              # "line", "curve", "fill", "stroke", "text", "image"
        self.points = points or []    # list of (x,y) points
        self.color = color            # (r,g,b)
        self.text = text              # text content (for text primitives)
        self.baseline = baseline      # [(x0,y0), (x1,y1)]
        self.height = height          # font size
        self.image = image            # decoded image array
        self.width = width            # image width
        self.transform = transform    # 3x3 CTM
        self.line_width = line_width  # stroke width

    def __repr__(self):
        return f"<Primitive {self.kind}>"


# ============================================================
# Graphics State
# ============================================================

def identity_mat():
    return np.eye(3, dtype=float)

def multiply(a, b):
    return a @ b

def translate(tx, ty):
    return np.array([[1, 0, tx],
                     [0, 1, ty],
                     [0, 0,  1]], dtype=float)

def scale(sx, sy):
    return np.array([[sx, 0, 0],
                     [0, sy, 0],
                     [0, 0,  1]], dtype=float)

def rotate(angle):
    c = np.cos(angle)
    s = np.sin(angle)
    return np.array([[c, -s, 0],
                     [s,  c, 0],
                     [0,  0, 1]], dtype=float)


class GraphicsState:
    def __init__(self):
        self.CTM = identity_mat()
        self.stroke_rgb = (0, 0, 0)
        self.fill_rgb = (0, 0, 0)
        self.line_width = 1.0

        # Text state
        self.font = None
        self.font_size = 12
        self.text_matrix = identity_mat()
        self.text_line_matrix = identity_mat()

    def clone(self):
        g = GraphicsState()
        g.CTM = self.CTM.copy()
        g.stroke_rgb = self.stroke_rgb
        g.fill_rgb = self.fill_rgb
        g.line_width = self.line_width
        g.font = self.font
        g.font_size = self.font_size
        g.text_matrix = self.text_matrix.copy()
        g.text_line_matrix = self.text_line_matrix.copy()
        return g


# ============================================================
# Tokenizer
# ============================================================

class PDFTokenizer:
    """
    Tokenizes PDF content streams.
    Handles numbers, names, strings, arrays, operators.
    """
    def __init__(self, data: bytes):
        self.text = data.decode("latin1", errors="ignore")
        self.pos = 0
        self.length = len(self.text)

    def skip_ws(self):
        while self.pos < self.length and self.text[self.pos].isspace():
            self.pos += 1

    def next(self):
        self.skip_ws()
        if self.pos >= self.length:
            return None

        c = self.text[self.pos]

        # Number or operator starting with number
        if c.isdigit() or c in "+-.":
            return self.read_number_or_operator()

        # Name
        if c == "/":
            return self.read_name()

        # String
        if c == "(":
            return self.read_string()

        # Array
        if c == "[":
            self.pos += 1
            return "["

        if c == "]":
            self.pos += 1
            return "]"

        # Otherwise it's operator token
        return self.read_operator()

    def read_number_or_operator(self):
        start = self.pos
        while self.pos < self.length and (self.text[self.pos].isalnum() or self.text[self.pos] in "+-.,"):
            self.pos += 1
        return self.text[start:self.pos]

    def read_name(self):
        start = self.pos
        self.pos += 1
        while self.pos < self.length and not self.text[self.pos].isspace():
            ch = self.text[self.pos]
            if ch in "[]()<>/":
                break
            self.pos += 1
        return self.text[start:self.pos]

    def read_string(self):
        self.pos += 1
        depth = 1
        start = self.pos
        while self.pos < self.length:
            if self.text[self.pos] == "(":
                depth += 1
            elif self.text[self.pos] == ")":
                depth -= 1
                if depth == 0:
                    s = self.text[start:self.pos]
                    self.pos += 1
                    return s
            self.pos += 1
        return ""

    def read_operator(self):
        start = self.pos
        while self.pos < self.length and not self.text[self.pos].isspace():
            if self.text[self.pos] in "[]()":
                break
            self.pos += 1
        return self.text[start:self.pos]


# ============================================================
# PDF Content Stream Interpreter
# ============================================================

class PDFInterpreter:
    def __init__(self, resources):
        self.resources = resources
        self.gs = GraphicsState()
        self.stack = []         # operand stack
        self.gs_stack = []      # graphics state stack
        self.current_path = []  # current path segments
        self.primitives = []    # output primitives
        self.in_text = False

    # -------------------------------
    # Utility
    # -------------------------------

    def push(self, x):
        self.stack.append(x)

    def pop(self):
        return self.stack.pop() if self.stack else None

    def popn(self, n):
        vals = self.stack[-n:]
        self.stack = self.stack[:-n]
        return vals

    def to_float(self, x):
        try:
            return float(x)
        except:
            return 0.0

    def current_color(self, fill=False):
        return self.gs.fill_rgb if fill else self.gs.stroke_rgb

    # -------------------------------
    # Path Construction
    # -------------------------------

    def op_moveto(self, operands):
        y = self.to_float(operands.pop())
        x = self.to_float(operands.pop())
        self.current_path.append(("M", (x, y)))

    def op_lineto(self, operands):
        y = self.to_float(operands.pop())
        x = self.to_float(operands.pop())
        self.current_path.append(("L", (x, y)))

    def op_curve(self, operands):
        y3 = self.to_float(operands.pop())
        x3 = self.to_float(operands.pop())
        y2 = self.to_float(operands.pop())
        x2 = self.to_float(operands.pop())
        y1 = self.to_float(operands.pop())
        x1 = self.to_float(operands.pop())
        self.current_path.append(("C", (x1, y1, x2, y2, x3, y3)))

    def op_closepath(self, operands):
        self.current_path.append(("H",))

    def op_rect(self, operands):
        h = self.to_float(operands.pop())
        w = self.to_float(operands.pop())
        y = self.to_float(operands.pop())
        x = self.to_float(operands.pop())
        self.current_path.append(("RE", (x, y, w, h)))

    # -------------------------------
    # Path Painting
    # -------------------------------

    def stroke_current_path(self):
        self.primitives.append(
            Primitive("stroke",
                      points=list(self.current_path),
                      color=self.gs.stroke_rgb,
                      transform=self.gs.CTM.copy(),
                      line_width=self.gs.line_width)
        )
        self.current_path = []

    def fill_current_path(self):
        self.primitives.append(
            Primitive("fill",
                      points=list(self.current_path),
                      color=self.gs.fill_rgb,
                      transform=self.gs.CTM.copy())
        )
        self.current_path = []

    def op_stroke(self, operands):
        self.stroke_current_path()

    def op_fill(self, operands):
        self.fill_current_path()

    def op_fill_eo(self, operands):
        self.fill_current_path()

    def op_stroke_fill(self, operands):
        # stroke + fill → make two primitives
        cp = list(self.current_path)
        self.primitives.append(
            Primitive("fill",
                      points=cp,
                      color=self.gs.fill_rgb,
                      transform=self.gs.CTM.copy()))
        self.primitives.append(
            Primitive("stroke",
                      points=cp,
                      color=self.gs.stroke_rgb,
                      transform=self.gs.CTM.copy(),
                      line_width=self.gs.line_width))
        self.current_path = []

    def op_endpath(self, operands):
        self.current_path = []

    # -------------------------------
    # Graphics State
    # -------------------------------

    def op_push(self, operands):
        self.gs_stack.append(self.gs.clone())

    def op_pop(self, operands):
        if self.gs_stack:
            self.gs = self.gs_stack.pop()

    def op_setlinewidth(self, operands):
        self.gs.line_width = self.to_float(operands.pop())

    def op_concat(self, operands):
        f = list(map(self.to_float, self.popn(6)))
        m = np.array([[f[0], f[1], f[4]],
                      [f[2], f[3], f[5]],
                      [0,     0,     1]], dtype=float)
        self.gs.CTM = multiply(self.gs.CTM, m)

    # -------------------------------
    # Color Operators
    # -------------------------------

    def op_g(self, operands):  # fill gray
        g = self.to_float(operands.pop())
        self.gs.fill_rgb = (g, g, g)

    def op_G(self, operands):  # stroke gray
        g = self.to_float(operands.pop())
        self.gs.stroke_rgb = (g, g, g)

    def op_rg(self, operands):  # fill RGB
        b = self.to_float(operands.pop())
        g = self.to_float(operands.pop())
        r = self.to_float(operands.pop())
        self.gs.fill_rgb = (r, g, b)

    def op_RG(self, operands):  # stroke RGB
        b = self.to_float(operands.pop())
        g = self.to_float(operands.pop())
        r = self.to_float(operands.pop())
        self.gs.stroke_rgb = (r, g, b)

    # -------------------------------
    # Text Operators
    # -------------------------------

    def op_BT(self, operands):
        self.in_text = True
        self.gs.text_matrix = identity_mat()
        self.gs.text_line_matrix = identity_mat()

    def op_ET(self, operands):
        self.in_text = False

    def op_Tf(self, operands):
        font_size = self.to_float(operands.pop())
        font_name = operands.pop()
        self.gs.font = font_name
        self.gs.font_size = font_size

    def op_Td(self, operands):
        ty = self.to_float(operands.pop())
        tx = self.to_float(operands.pop())
        tm = translate(tx, ty)
        self.gs.text_matrix = multiply(tm, self.gs.text_matrix)
        self.gs.text_line_matrix = self.gs.text_matrix.copy()

    def op_Tm(self, operands):
        f = list(map(self.to_float, self.popn(6)))
        self.gs.text_matrix = np.array([[f[0], f[1], f[4]],
                                        [f[2], f[3], f[5]],
                                        [0,    0,     1]], dtype=float)
        self.gs.text_line_matrix = self.gs.text_matrix.copy()

    def op_Tstar(self, operands):
        # Move to start of next line: (0, -leading)
        self.gs.text_matrix = multiply(translate(0, -self.gs.font_size),
                                       self.gs.text_line_matrix.copy())

    def op_Tj(self, operands):
        s = operands.pop()
        self.emit_text(s)

    def op_TJ(self, operands):
        arr = operands.pop()
        if not isinstance(arr, list):
            return
        text = "".join(x for x in arr if isinstance(x, str))
        self.emit_text(text)

    def emit_text(self, text):
        if not text:
            return
        # baseline vector: (0,0) → (w,0)
        w = len(text) * (self.gs.font_size * 0.5)  # average-width approx
        p0 = np.array([0, 0, 1])
        p1 = np.array([w, 0, 1])

        TM = self.gs.text_matrix
        CTM = self.gs.CTM
        full = multiply(CTM, TM)

        bp0 = full @ p0
        bp1 = full @ p1

        self.primitives.append(
            Primitive("text",
                      text=text,
                      baseline=[(bp0[0], bp0[1]), (bp1[0], bp1[1])],
                      height=self.gs.font_size,
                      color=self.gs.fill_rgb,
                      transform=full.copy())
        )

        # advance text matrix
        advance = translate(w, 0)
        self.gs.text_matrix = multiply(advance, self.gs.text_matrix)

    # -------------------------------
    # Image XObjects
    # -------------------------------

    def op_Do(self, operands):
        name = operands.pop()
        if name not in self.resources.get("XObject", {}):
            return
        xobj = self.resources["XObject"][name]
        if xobj.get("/Subtype") != "/Image":
            return

        w = xobj.get("/Width", 0)
        h = xobj.get("/Height", 0)
        data = xobj.get_data()

        # Decode image
        filt = xobj.get("/Filter")
        if filt == "/FlateDecode":
            decoded = zlib.decompress(data)
            img = np.frombuffer(decoded, dtype=np.uint8)
            if len(img) == w*h:
                img = img.reshape((h, w))
            else:
                # assume RGB
                img = img.reshape((h, w, -1))

        elif filt == "/DCTDecode":
            # JPEG → use Pillow
            from PIL import Image
            import io
            im = Image.open(io.BytesIO(data))
            img = np.array(im)

        else:
            # Unsupported – ignore for now
            return

        self.primitives.append(
            Primitive("image",
                      image=img,
                      width=w,
                      transform=self.gs.CTM.copy(),
                      color=None)
        )

    # -------------------------------
    # Master Operator Dispatch
    # -------------------------------

    def execute(self, operator):
        ops = self.stack

        dispatch = {
            "m": self.op_moveto,
            "l": self.op_lineto,
            "c": self.op_curve,
            "v": self.op_curve,   # simplified
            "y": self.op_curve,   # simplified
            "h": self.op_closepath,
            "re": self.op_rect,

            "S": self.op_stroke,
            "s": self.op_stroke,
            "f": self.op_fill,
            "F": self.op_fill,
            "f*": self.op_fill_eo,
            "B": self.op_stroke_fill,
            "B*": self.op_stroke_fill,
            "n": self.op_endpath,

            "q": self.op_push,
            "Q": self.op_pop,
            "w": self.op_setlinewidth,
            "cm": self.op_concat,

            "g": self.op_g,
            "G": self.op_G,
            "rg": self.op_rg,
            "RG": self.op_RG,

            "BT": self.op_BT,
            "ET": self.op_ET,
            "Tf": self.op_Tf,
            "Td": self.op_Td,
            "TD": self.op_Td,
            "Tm": self.op_Tm,
            "T*": self.op_Tstar,
            "Tj": self.op_Tj,
            "TJ": self.op_TJ,

            "Do": self.op_Do
        }

        if operator in dispatch:
            handler = dispatch[operator]
            handler(ops)
            # clear stack if operator consumed items
            return

        # otherwise it's an operand-like token
        self.push(operator)

    # -------------------------------
    # Interpret Stream
    # -------------------------------

    def interpret(self, stream_bytes: bytes):
        tokens = PDFTokenizer(stream_bytes)

        while True:
            tok = tokens.next()
            if tok is None:
                break

            if tok == "[":
                arr = []
                while True:
                    t = tokens.next()
                    if t == "]" or t is None:
                        break
                    arr.append(t)
                self.push(arr)
                continue

            # numbers
            if re.match(r"^[+-]?\d+(\.\d+)?$", tok):
                self.push(tok)
                continue

            # names
            if tok.startswith("/"):
                self.push(tok)
                continue

            # string
            if "(" not in tok and ")" not in tok and len(tok) > 0:
                # operator
                self.execute(tok)
                continue

            # fallback
            self.push(tok)

        return self.primitives


# ============================================================
# Page Interpreter (Public API)
# ============================================================

def interpret_page(pypdf_page):
    """
    Given a pypdf Page object, return a list of Primitive objects.
    """
    # Gather resources
    resources = pypdf_page.get("/Resources", {})

    # Extract content stream
    contents = pypdf_page.get_contents()
    if contents is None:
        return []

    if not isinstance(contents, list):
        content_streams = [contents]
    else:
        content_streams = contents

    interpreter = PDFInterpreter(resources)

    for c in content_streams:
        data = c.get_data()
        interpreter.interpret(data)

    return interpreter.primitives


# ============================================================
# Layer 2: Page Normalization
# ============================================================

class NormalizedPath:
    def __init__(self, segments, stroke=None, fill=None, width=1.0):
        self.segments = segments      # list of ("M",(x,y)), ("L",(x,y)), ("C",(6 floats)), ("Z",)
        self.stroke = stroke          # (r,g,b) or None
        self.fill = fill              # (r,g,b) or None
        self.width = width

class NormalizedText:
    def __init__(self, text, baseline, height, color):
        self.text = text
        self.baseline = baseline      # ((x0,y0),(x1,y1))
        self.height = height
        self.color = color            # fill color
        # derive bounding box approximations
        self.box = self.compute_box()

    def compute_box(self):
        (x0,y0),(x1,y1) = self.baseline
        w = np.hypot(x1 - x0, y1 - y0)
        h = self.height
        # box aligned with baseline
        # For simplicity assume vertical up is (normal of baseline)
        dx = (x1 - x0) / w if w else 1
        dy = (y1 - y0) / w if w else 0
        # perpendicular
        px = -dy
        py = dx
        # corners
        return [
            (x0, y0),
            (x1, y1),
            (x1 + px*h, y1 + py*h),
            (x0 + px*h, y0 + py*h)
        ]

class NormalizedImage:
    def __init__(self, img, width, height, transform):
        self.img = img                # numpy array
        self.width = width
        self.height = height
        self.transform = transform    # 3x3

class PageModel:
    def __init__(self, width, height):
        self.width = width
        self.height = height
        self.paths = []   # list of NormalizedPath
        self.text = []    # list of NormalizedText
        self.images = []  # list of NormalizedImage
        self.other = []   # any raw primitives not covered

# ============================================================
# Coordinate Transformation Helpers
# ============================================================

def apply_transform(pt, M):
    v = np.array([pt[0], pt[1], 1.0])
    r = M @ v
    return (float(r[0]), float(r[1]))

def convert_segments(raw_segments, M):
    """
    raw path segments from Layer 1:
        ("M",(x,y))
        ("L",(x,y))
        ("C",(x1,y1,x2,y2,x3,y3))
        ("H",)
        ("RE",(x,y,w,h))

    Convert everything into ("M"),("L"),("C"),("Z") canonical form.
    """
    out = []
    for seg in raw_segments:
        op = seg[0]

        # moveto
        if op == "M":
            (x,y) = seg[1]
            out.append(("M", apply_transform((x,y), M)))

        # lineto
        elif op == "L":
            (x,y) = seg[1]
            out.append(("L", apply_transform((x,y), M)))

        # closepath
        elif op == "H":
            out.append(("Z",))

        # cubic Bezier
        elif op == "C":
            (x1,y1,x2,y2,x3,y3) = seg[1]
            p1 = apply_transform((x1,y1), M)
            p2 = apply_transform((x2,y2), M)
            p3 = apply_transform((x3,y3), M)
            out.append(("C", p1 + p2 + p3))

        # rectangle shorthand
        elif op == "RE":
            (x,y,w,h) = seg[1]
            p0 = apply_transform((x,   y),   M)
            p1 = apply_transform((x+w, y),   M)
            p2 = apply_transform((x+w, y+h), M)
            p3 = apply_transform((x,   y+h), M)
            out.extend([
                ("M", p0),
                ("L", p1),
                ("L", p2),
                ("L", p3),
                ("Z",)
            ])

    return out

# ============================================================
# Main Normalization Function
# ============================================================

def normalize_page(primitives, media_box):
    """
    primitives: output of Layer 1
    media_box: PDF /MediaBox array [x0,y0,x1,y1]

    Returns PageModel.
    """

    x0,y0,x1,y1 = map(float, media_box)
    width = x1 - x0
    height = y1 - y0

    page = PageModel(width, height)

    for prim in primitives:

        # ----------------------------
        # Paths: stroke or fill
        # ----------------------------
        if prim.kind in ("stroke","fill"):
            segs = convert_segments(prim.points, prim.transform)
            stroke = prim.color if prim.kind == "stroke" else None
            fill   = prim.color if prim.kind == "fill" else None
            page.paths.append(
                NormalizedPath(segs, stroke=stroke, fill=fill, width=prim.line_width)
            )

        # ----------------------------
        # Text
        # ----------------------------
        elif prim.kind == "text":
            # baseline is already absolute from Layer 1
            page.text.append(
                NormalizedText(prim.text, prim.baseline, prim.height, prim.color)
            )

        # ----------------------------
        # Images
        # ----------------------------
        elif prim.kind == "image":
            page.images.append(
                NormalizedImage(
                    prim.image,
                    prim.width,
                    prim.image.shape[0] if prim.image is not None else 0,
                    prim.transform
                )
            )

        # ----------------------------
        # Anything else (rare)
        # ----------------------------
        else:
            page.other.append(prim)

    return page


# ============================================================
# Public API: normalize all pages
# ============================================================

def load_pdf_normalized(path):
    from pypdf import PdfReader
    r = PdfReader(path)
    normalized_pages = []

    for p in r.pages:
        prims = interpret_page(p)
        mb = p.mediabox
        model = normalize_page(prims, mb)
        normalized_pages.append(model)

    return normalized_pages


#!/usr/bin/env python3
import numpy as np
import math

# ============================================================
# Camera (2D variant for PDF)
# ============================================================

class PDFCam:
    """
    A camera similar to cursed3d:
    - position (tx, ty)
    - scale (zoom)
    - rotation (radians)
    - projection into screen coordinates
    """
    def __init__(self):
        self.tx = 0.0
        self.ty = 0.0
        self.zoom = 1.0
        self.rot = 0.0

    def transform(self, pts):
        """
        pts: Nx2
        return transformed Nx2
        """
        c = math.cos(self.rot)
        s = math.sin(self.rot)
        R = np.array([[c, -s],
                      [s,  c]])
        out = (pts @ R.T) * self.zoom
        out[:, 0] += self.tx
        out[:, 1] += self.ty
        return out


# ============================================================
# Framebuffer
# ============================================================

class Framebuffer:
    def __init__(self, w, h):
        self.w = w
        self.h = h

        # store grayscale value 0..1
        self.img = np.zeros((h, w), dtype=float)

        # depth buffer (for draw order)
        self.z = np.full((h, w), np.inf)

    def blend(self, x, y, val, depth=0):
        """Blend a pixel into framebuffer if nearer."""
        if x < 0 or y < 0 or x >= self.w or y >= self.h:
            return
        if depth <= self.z[y, x]:
            self.z[y, x] = depth
            self.img[y, x] = val

    def to_ascii(self):
        scale = " .:-=+*#%@"
        out = []
        for row in self.img:
            s = "".join(scale[int(v * (len(scale)-1))] for v in row)
            out.append(s)
        return "\n".join(out)

    def to_block(self):
        scale = " ░▒▓█"
        out = []
        for row in self.img:
            s = "".join(scale[int(v * (len(scale)-1))] for v in row)
            out.append(s)
        return "\n".join(out)

    def to_braille(self):
        """
        True 2x4 braille cell rendering.
        """
        H, W = self.img.shape
        out_h = H // 4
        out_w = W // 2
        lines = []

        for cy in range(out_h):
            line = []
            for cx in range(out_w):
                bits = 0
                for dy in range(4):
                    for dx in range(2):
                        y = cy*4 + dy
                        x = cx*2 + dx
                        if self.img[y, x] > 0.5:
                            bit = dy*2 + dx
                            bits |= (1 << bit)
                line.append(chr(0x2800 + bits))
            lines.append("".join(line))

        return "\n".join(lines)


# ============================================================
# Vector Utils
# ============================================================

def rasterize_line(fb, x0, y0, x1, y1, depth, val):
    """
    Bresenham with grayscale assignment.
    """
    dx = abs(x1 - x0)
    dy = -abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    err = dx + dy

    while True:
        fb.blend(x0, y0, val, depth)
        if x0 == x1 and y0 == y1:
            break
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x0 += sx
        if e2 <= dx:
            err += dx
            y0 += sy


def rasterize_polygon(fb, pts, depth, val):
    """
    Simple scanline fill.
    """
    pts = np.array(pts, float)
    ys = pts[:,1]
    miny = max(int(np.floor(ys.min())), 0)
    maxy = min(int(np.ceil(ys.max())), fb.h-1)

    for y in range(miny, maxy+1):
        xints = []
        for i in range(len(pts)):
            x1, y1 = pts[i]
            x2, y2 = pts[(i+1) % len(pts)]

            if y1 == y2:
                continue
            if (y >= min(y1, y2)) and (y < max(y1, y2)):
                t = (y - y1) / (y2 - y1)
                x = x1 + t * (x2 - x1)
                xints.append(x)

        xints.sort()
        for j in range(0, len(xints), 2):
            x0 = int(math.ceil(xints[j]))
            x1 = int(math.floor(xints[j+1]))
            for x in range(x0, x1+1):
                fb.blend(x, y, val, depth)


def rasterize_image(fb, img, pts, depth):
    """
    pts is the transformed quad:
        [(x0,y0), (x1,y1), (x2,y2), (x3,y3)]
    Simple bilinear mapping into framebuffer.
    """
    if img.ndim == 3:
        # collapse to grayscale
        img_gray = img[..., :3].mean(axis=2) / 255.0
    else:
        img_gray = img / 255.0

    h, w = img_gray.shape
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]

    minx = max(int(min(xs)), 0)
    maxx = min(int(max(xs)), fb.w-1)
    miny = max(int(min(ys)), 0)
    maxy = min(int(max(ys)), fb.h-1)

    # Only axis aligned rect supported (Layer 3)
    for y in range(miny, maxy+1):
        for x in range(minx, maxx+1):
            u = (x - xs[0]) / max(1, xs[1] - xs[0])
            v = (y - ys[0]) / max(1, ys[3] - ys[0])
            if 0 <= u < 1 and 0 <= v < 1:
                iu = int(u * (w-1))
                iv = int(v * (h-1))
                fb.blend(x, y, float(img_gray[iv, iu]), depth)


# ============================================================
# Primitive -> Screen pipeline
# ============================================================

class PDFRenderer:
    """
    Takes:
        - list of primitives (from Layer 1)
        - camera
        - width/height
        - shading mode ("ascii","block","braille")

    Produces a framebuffer of characters.
    """
    def __init__(self, w, h):
        self.w = w
        self.h = h

    def render(self, primitives, cam, mode="ascii"):
        fb = Framebuffer(self.w, self.h)

        for depth, prim in enumerate(primitives):
            kind = prim.kind

            # ---------------------
            # STROKE
            # ---------------------
            if kind == "stroke":
                pts = self.expand_path(prim.points, prim.transform)
                for i in range(len(pts)-1):
                    p0 = cam.transform(np.array([pts[i]]))[0]
                    p1 = cam.transform(np.array([pts[i+1]]))[0]

                    rasterize_line(
                        fb,
                        int(p0[0]), int(self.h - 1 - p0[1]),
                        int(p1[0]), int(self.h - 1 - p1[1]),
                        depth,
                        self.color_to_gray(prim.color)
                    )

            # ---------------------
            # FILL
            # ---------------------
            elif kind == "fill":
                pts = self.expand_polygon(prim.points, prim.transform)
                pts = cam.transform(pts)
                pts_screen = [(int(p[0]), int(self.h - 1 - p[1])) for p in pts]

                rasterize_polygon(
                    fb,
                    pts_screen,
                    depth,
                    self.color_to_gray(prim.color)
                )

            # ---------------------
            # TEXT
            # ---------------------
            elif kind == "text":
                bp0, bp1 = prim.baseline
                bp = np.array([bp0, bp1])
                bp = cam.transform(bp)

                # draw baseline
                rasterize_line(
                    fb,
                    int(bp[0,0]), int(self.h - 1 - bp[0,1]),
                    int(bp[1,0]), int(self.h - 1 - bp[1,1]),
                    depth,
                    self.color_to_gray(prim.color)
                )

            # ---------------------
            # IMAGE
            # ---------------------
            elif kind == "image":
                w = prim.width
                h_px = prim.image.shape[0]

                # compute rectangle corners
                p0 = np.array([0, 0, 1])
                p1 = np.array([w, 0, 1])
                p2 = np.array([w, h_px, 1])
                p3 = np.array([0, h_px, 1])

                T = prim.transform
                pts = np.array([
                    (T @ p0)[:2],
                    (T @ p1)[:2],
                    (T @ p2)[:2],
                    (T @ p3)[:2]
                ])

                pts = cam.transform(pts)
                pts_screen = [(p[0], self.h - 1 - p[1]) for p in pts]

                rasterize_image(
                    fb,
                    prim.image,
                    pts_screen,
                    depth
                )

        # -------------------------
        # Choose shading mode
        # -------------------------
        if mode == "ascii":
            return fb.to_ascii()
        elif mode == "block":
            return fb.to_block()
        elif mode == "braille":
            return fb.to_braille()
        else:
            return fb.to_ascii()

    # ============================================================
    # helpers
    # ============================================================

    @staticmethod
    def color_to_gray(rgb):
        if rgb is None:
            return 0
        r, g, b = rgb
        return (0.299*r + 0.587*g + 0.114*b)

    def expand_path(self, pts, T):
        """
        Convert PDF path segments into flat point list.
        Only linear edges for Layer 3.
        """
        out = []
        current = None

        for seg in pts:
            t = seg[0]

            if t == "M":
                _, (x, y) = seg
                p = (T @ np.array([x, y, 1]))[:2]
                out.append(p)
                current = p

            elif t == "L":
                _, (x, y) = seg
                p = (T @ np.array([x, y, 1]))[:2]
                out.append(p)
                current = p

            elif t == "C":
                # linearize cubic curve
                _, c = seg
                x1,y1,x2,y2,x3,y3 = c
                p0 = current
                p1 = (T @ np.array([x1,y1,1]))[:2]
                p2 = (T @ np.array([x2,y2,1]))[:2]
                p3 = (T @ np.array([x3,y3,1]))[:2]

                for t in np.linspace(0, 1, 20):
                    p = (
                        (1-t)**3 * p0 +
                        3*(1-t)**2 * t * p1 +
                        3*(1-t)*t**2 * p2 +
                        t**3 * p3
                    )
                    out.append(p)
                current = p3

            elif t == "RE":
                _, (x,y,w,h) = seg
                rect = [
                    (x, y),
                    (x+w, y),
                    (x+w, y+h),
                    (x, y+h),
                    (x, y)
                ]
                for (rx,ry) in rect:
                    p = (T @ np.array([rx, ry, 1]))[:2]
                    out.append(p)
                current = out[-1]

        return out

    def expand_polygon(self, pts, T):
        # Same as expand_path but returns closed polygon
        out = self.expand_path(pts, T)
        if len(out) > 0 and not np.allclose(out[0], out[-1]):
            out.append(out[0])
        return np.array(out)


#!/usr/bin/env python3
import curses
import time

# expects:
#   load_pdf_and_interpret(path) -> list[list[Primitive]]
#   PDFRenderer(w,h)
#   PDFCam()

from layer1_pdf_interpreter import load_pdf_and_interpret
from layer3_renderer import PDFRenderer, PDFCam


# ============================================================
# UTIL
# ============================================================

def clamp(v, a, b):
    return max(a, min(b, v))


# ============================================================
# MAIN VIEWER
# ============================================================

class PDFCursesViewer:
    def __init__(self, path):
        self.path = path
        self.pages = load_pdf_and_interpret(path)
        self.page_idx = 0

        self.cam = PDFCam()
        self.mode = "ascii"

        self.spin = False
        self.last_resize = (0, 0)

    # ---------------------------------------------------------
    # RENDER
    # ---------------------------------------------------------

    def draw_page(self, scr):
        h, w = scr.getmaxyx()

        # Avoid negative or tiny dimensions
        if h < 5 or w < 10:
            scr.addstr(0, 0, "Window too small")
            return

        # Top bar: path + page info
        top = f"{self.path}  Page {self.page_idx+1}/{len(self.pages)}  [{self.mode}]"
        try:
            scr.addstr(0, 0, top[:w-1])
        except:
            pass

        # Render area is from row 1 to h-3
        rh = h - 3
        rw = w

        renderer = PDFRenderer(rw, rh)
        primitives = self.pages[self.page_idx]
        frame = renderer.render(primitives, self.cam, self.mode)

        # Draw frame
        for i, line in enumerate(frame.split("\n")):
            if i+1 >= h-2:
                break
            try:
                scr.addstr(i+1, 0, line[:w-1])
            except:
                pass

        # Bottom instructions
        help1 = "[Arrows] Move  [A/D] Rot  [+/−] Zoom  [PgUp/PgDn] Page  [M] Mode  [Space] Spin  [Q] Quit"
        help2 = "[Home] Fit  [R] Reset Camera"

        try:
            scr.addstr(h-2, 0, help1[:w-1])
            scr.addstr(h-1, 0, help2[:w-1])
        except:
            pass

    # ---------------------------------------------------------
    # CAMERA FIT
    # ---------------------------------------------------------

    def fit_camera(self):
        """
        Fit camera to current page primitives rough bounds.
        We use a simple bounding-box of all primitive points.
        """
        prims = self.pages[self.page_idx]

        xs = []
        ys = []

        for p in prims:
            # Only consider geometry / text baselines
            if p.kind in ("stroke", "fill"):
                for seg in p.points:
                    if len(seg) == 1:
                        continue
                    if seg[0] in ("M", "L"):
                        _, (x, y) = seg
                        xs.append(x)
                        ys.append(y)
                    elif seg[0] == "RE":
                        _, (x,y,w,h) = seg
                        xs.extend([x, x+w])
                        ys.extend([y, y+h])
                    elif seg[0] == "C":
                        _, c = seg
                        x1,y1,x2,y2,x3,y3 = c
                        xs.extend([x1,x2,x3])
                        ys.extend([y1,y2,y3])

            elif p.kind == "text":
                (x0,y0), (x1,y1) = p.baseline
                xs.extend([x0, x1])
                ys.extend([y0, y1])

            elif p.kind == "image":
                w = p.width
                h = p.image.shape[0]
                T = p.transform
                corners = [
                    (0,0,1),
                    (w,0,1),
                    (w,h,1),
                    (0,h,1)
                ]
                for cx,cy,_ in corners:
                    px,py,_ = T @ np.array([cx,cy,1])
                    xs.append(px)
                    ys.append(py)

        if not xs or not ys:
            self.cam.zoom = 1.0
            self.cam.tx = 0
            self.cam.ty = 0
            return

        xmin, xmax = min(xs), max(xs)
        ymin, ymax = min(ys), max(ys)

        # Center
        cx = (xmin + xmax) / 2
        cy = (ymin + ymax) / 2

        # Reset rotation
        self.cam.rot = 0.0

        # Fit zoom so width maps to screen width
        fw = xmax - xmin
        fh = ymax - ymin
        if fw <= 0: fw = 1
        if fh <= 0: fh = 1

        # Rough scaling — perfect fit not required
        self.cam.zoom = 0.8 * min(80/fw, 40/fh)
        self.cam.tx = -cx * self.cam.zoom + 40
        self.cam.ty = -cy * self.cam.zoom + 20

    # ---------------------------------------------------------
    # INPUT LOOP
    # ---------------------------------------------------------

    def loop(self, scr):
        curses.curs_set(0)
        scr.nodelay(True)
        scr.keypad(True)

        self.fit_camera()

        while True:
            scr.clear()
            self.draw_page(scr)
            scr.refresh()
            time.sleep(0.02)

            if self.spin:
                self.cam.rot += 0.02

            k = scr.getch()
            if k == -1:
                continue

            # QUIT
            if k in (ord('q'), ord('Q'), 27):
                break

            # PAGE NAV
            if k in (curses.KEY_PPAGE,):
                self.page_idx = max(0, self.page_idx - 1)
            elif k in (curses.KEY_NPAGE,):
                self.page_idx = min(len(self.pages)-1, self.page_idx + 1)

            # MODE
            elif k == ord('m'):
                if self.mode == "ascii":
                    self.mode = "block"
                elif self.mode == "block":
                    self.mode = "braille"
                else:
                    self.mode = "ascii"

            # CAMERA
            elif k == curses.KEY_UP:
                self.cam.ty += 10
            elif k == curses.KEY_DOWN:
                self.cam.ty -= 10
            elif k == curses.KEY_LEFT:
                self.cam.tx += 10
            elif k == curses.KEY_RIGHT:
                self.cam.tx -= 10

            elif k == ord('+') or k == ord('='):
                self.cam.zoom *= 1.2
            elif k == ord('-'):
                self.cam.zoom /= 1.2

            elif k == ord('a'):
                self.cam.rot -= 0.1
            elif k == ord('d'):
                self.cam.rot += 0.1

            elif k == ord('r'):
                self.cam = PDFCam()
                self.fit_camera()

            elif k == ord(' '):
                self.spin = not self.spin

            elif k == curses.KEY_HOME:
                self.fit_camera()


# ============================================================
# ENTRY POINT
# ============================================================

def main():
    import sys
    if len(sys.argv) < 2:
        print("Usage:\n  python pdf_curses_viewer.py myfile.pdf")
        return

    path = sys.argv[1]
    v = PDFCursesViewer(path)

    curses.wrapper(v.loop)


if __name__ == "__main__":
    main()


#!/usr/bin/env python3
import numpy as np
import math

# ============================================================
# Page Model (indexed primitives)
# ============================================================

class PageModel:
    """
    Bundles:
        - list of primitives
        - spatial index (uniform grid)
        - metadata lookup table
    """
    def __init__(self, primitives, cell=64):
        self.primitives = primitives
        self.cell = cell

        # grid[x][y] = [primitive indices]
        self.grid = {}
        self._build_index()

    def _build_index(self):
        for i, prim in enumerate(self.primitives):
            bbox = primitive_bbox(prim)
            if bbox is None:
                continue
            xmin, ymin, xmax, ymax = bbox

            gx0 = int(xmin // self.cell)
            gy0 = int(ymin // self.cell)
            gx1 = int(xmax // self.cell)
            gy1 = int(ymax // self.cell)

            for gx in range(gx0, gx1+1):
                for gy in range(gy0, gy1+1):
                    self.grid.setdefault((gx, gy), []).append(i)

    def candidates_at(self, x, y):
        gx = int(x // self.cell)
        gy = int(y // self.cell)
        return self.grid.get((gx, gy), [])

    def hit_test(self, x, y, tolerance=3):
        """
        Returns primitive indices that contain or are near (x,y).
        """
        hits = []
        for idx in self.candidates_at(x, y):
            prim = self.primitives[idx]
            if primitive_hit_test(prim, x, y, tolerance):
                hits.append(idx)
        return hits


# ============================================================
# Primitive Geometry Helpers
# ============================================================

def transform_points(pts, T):
    pts = np.array(pts, float)
    if pts.shape[1] == 2:
        pts_h = np.c_[pts, np.ones(len(pts))]
    else:
        pts_h = pts
    out = (T @ pts_h.T).T
    return out[:, :2]

def primitive_bbox(prim):
    if prim.kind in ("stroke", "fill"):
        pts = []

        for seg in prim.points:
            t = seg[0]
            if t == "M":
                pts.append(seg[1])
            elif t == "L":
                pts.append(seg[1])
            elif t == "C":
                c = seg[1]
                pts.extend([(c[0],c[1]), (c[2],c[3]), (c[4],c[5])])
            elif t == "RE":
                x,y,w,h = seg[1]
                pts.extend([
                    (x,y), (x+w,y), (x+w,y+h), (x,y+h)
                ])

        if not pts:
            return None

        pts = transform_points(pts, prim.transform)
        xs = pts[:,0]
        ys = pts[:,1]
        return (xs.min(), ys.min(), xs.max(), ys.max())

    elif prim.kind == "text":
        bp0, bp1 = prim.baseline
        h = prim.height
        pts = [
            bp0, bp1,
            (bp0[0], bp0[1] + h),
            (bp1[0], bp1[1] + h)
        ]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return (min(xs), min(ys), max(xs), max(ys))

    elif prim.kind == "image":
        img = prim.image
        h, w = img.shape[:2]

        p = [
            (0, 0),
            (w, 0),
            (w, h),
            (0, h)
        ]
        pts = transform_points(p, prim.transform)
        xs = pts[:,0]
        ys = pts[:,1]
        return (xs.min(), ys.min(), xs.max(), ys.max())

    return None


def primitive_hit_test(prim, x, y, tol):
    """
    Returns True if (x,y) hits the primitive.
    """
    if prim.kind == "stroke":
        pts = expand_points(prim)
        for i in range(len(pts)-1):
            if dist_point_segment((x,y), pts[i], pts[i+1]) < tol:
                return True
        return False

    elif prim.kind == "fill":
        pts = expand_points(prim)
        if point_in_polygon((x,y), pts):
            return True
        return False

    elif prim.kind == "text":
        bp0, bp1 = prim.baseline
        h = prim.height
        # Simple bounding box test
        bbox = primitive_bbox(prim)
        if bbox is None:
            return False
        xmin,ymin,xmax,ymax = bbox
        return (xmin - tol <= x <= xmax + tol and
                ymin - tol <= y <= ymax + tol)

    elif prim.kind == "image":
        bbox = primitive_bbox(prim)
        if bbox is None:
            return False
        xmin,ymin,xmax,ymax = bbox
        return (xmin <= x <= xmax and ymin <= y <= ymax)

    return False


def expand_points(prim):
    """
    Flatten path segments to points.
    For hit testing only.
    """
    pts = []
    T = prim.transform
    current = None

    for seg in prim.points:
        t = seg[0]
        if t == "M":
            x,y = seg[1]
            current = (T @ np.array([x,y,1]))[:2]
            pts.append(current)

        elif t == "L":
            x,y = seg[1]
            p = (T @ np.array([x,y,1]))[:2]
            pts.append(p)
            current = p

        elif t == "C":
            x1,y1,x2,y2,x3,y3 = seg[1]
            p0 = current
            p1 = (T @ np.array([x1,y1,1]))[:2]
            p2 = (T @ np.array([x2,y2,1]))[:2]
            p3 = (T @ np.array([x3,y3,1]))[:2]
            for t in np.linspace(0,1,30):
                p = (
                    (1-t)**3 * p0 +
                    3*(1-t)**2*t * p1 +
                    3*(1-t)*t**2 * p2 +
                    t**3*p3
                )
                pts.append(p)
            current = p3

        elif t == "RE":
            x,y,w,h = seg[1]
            rect = [
                (x,y),(x+w,y),(x+w,y+h),(x,y+h),(x,y)
            ]
            for rx,ry in rect:
                p = (T @ np.array([rx,ry,1]))[:2]
                pts.append(p)
            current = pts[-1]

    return pts


# ============================================================
# Geometry Tools
# ============================================================

def dist_point_segment(p, a, b):
    p = np.array(p, float)
    a = np.array(a, float)
    b = np.array(b, float)
    ab = b - a
    t = np.dot(p - a, ab) / (np.dot(ab, ab) + 1e-9)
    t = max(0, min(1, t))
    proj = a + t*ab
    return np.linalg.norm(p - proj)

def point_in_polygon(p, poly):
    x,y = p
    inside = False
    for i in range(len(poly)):
        x1,y1 = poly[i]
        x2,y2 = poly[(i+1)%len(poly)]
        if ((y1 > y) != (y2 > y)) and \
           (x < (x2-x1)*(y-y1)/(y2-y1+1e-9) + x1):
            inside = not inside
    return inside


# ============================================================
# Metadata extraction
# ============================================================

def summarize_primitive(prim, idx=None):
    """
    Returns a dict of human-readable metadata.
    """
    out = {}
    if idx is not None:
        out["index"] = idx
    out["kind"] = prim.kind

    if prim.color is not None:
        out["color"] = prim.color

    if prim.transform is not None:
        out["transform"] = prim.transform.copy()

    if prim.kind in ("stroke","fill"):
        out["path_segments"] = len(prim.points)

    if prim.kind == "text":
        out["text"] = prim.text
        out["font_size"] = prim.height
        out["baseline"] = prim.baseline

    if prim.kind == "image":
        img = prim.image
        h,w = img.shape[:2]
        out["image_width"] = w
        out["image_height"] = h
        out["channels"] = img.shape[2] if img.ndim == 3 else 1

    bbox = primitive_bbox(prim)
    if bbox:
        out["bbox"] = bbox

    return out


# ============================================================
# Highlight Mask
# ============================================================

def build_highlight_mask(width, height, primitives, indices, cam):
    """
    Returns a binary mask H[y,x] = 1 for highlighted pixels.
    Perfect for inversion or underline effects in curses.
    """
    H = np.zeros((height, width), dtype=np.uint8)

    for idx in indices:
        prim = primitives[idx]

        if prim.kind in ("stroke","text"):
            pts = expand_points(prim)
            pts = cam.transform(np.array(pts))
            for i in range(len(pts)-1):
                p0 = pts[i]
                p1 = pts[i+1]
                raster_line_mask(H, p0, p1)

        elif prim.kind == "fill":
            pts = expand_points(prim)
            pts = cam.transform(np.array(pts))
            pts_screen = [(int(p[0]), int(height - 1 - p[1])) for p in pts]
            raster_polygon_mask(H, pts_screen)

        elif prim.kind == "image":
            bbox = primitive_bbox(prim)
            if bbox:
                xmin,ymin,xmax,ymax = bbox
                pts = np.array([
                    (xmin, ymin),
                    (xmax, ymin),
                    (xmax, ymax),
                    (xmin, ymax)
                ])
                pts = cam.transform(pts)
                pts_screen = [
                    (int(p[0]), int(height-1-p[1])) for p in pts
                ]
                raster_polygon_mask(H, pts_screen)

    return H


def raster_line_mask(H, p0, p1):
    h,w = H.shape
    x0,y0 = int(p0[0]), int(h-1-p0[1])
    x1,y1 = int(p1[0]), int(h-1-p1[1])

    dx = abs(x1-x0)
    dy = -abs(y1-y0)
    sx = 1 if x0<x1 else -1
    sy = 1 if y0<y1 else -1
    err = dx + dy

    while True:
        if 0 <= x0 < w and 0 <= y0 < h:
            H[y0, x0] = 1
        if x0 == x1 and y0 == y1:
            break
        e2 = 2*err
        if e2 >= dy:
            err += dy
            x0 += sx
        if e2 <= dx:
            err += dx
            y0 += sy


def raster_polygon_mask(H, pts):
    h,w = H.shape
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    miny = max(min(ys), 0)
    maxy = min(max(ys), h-1)

    for y in range(int(miny), int(maxy)+1):
        xints = []
        for i in range(len(pts)):
            x1,y1 = pts[i]
            x2,y2 = pts[(i+1)%len(pts)]
            if y1 == y2:
                continue
            if (y >= min(y1, y2)) and (y < max(y1, y2)):
                t = (y - y1) / (y2 - y1)
                x = x1 + t*(x2 - x1)
                xints.append(x)
        xints.sort()
        for j in range(0, len(xints), 2):
            x0 = int(max(0, math.ceil(xints[j])))
            x1 = int(min(w-1, math.floor(xints[j+1])))
            H[y, x0:x1+1] = 1


def inspect_font(font_name, resources):
    fonts = resources.get("/Font", {})
    if font_name not in fonts:
        return None

    fd = fonts[font_name]
    out = {
        "name": font_name,
        "Subtype": fd.get("/Subtype"),
        "BaseFont": fd.get("/BaseFont"),
        "Encoding": fd.get("/Encoding"),
        "ToUnicode": "present" if fd.get("/ToUnicode") else "none",
    }

    desc = fd.get("/FontDescriptor")
    if desc:
        out["FontDescriptor"] = {
            "Ascent": desc.get("/Ascent"),
            "Descent": desc.get("/Descent"),
            "CapHeight": desc.get("/CapHeight"),
            "ItalicAngle": desc.get("/ItalicAngle"),
            "Flags": desc.get("/Flags"),
            "StemV": desc.get("/StemV"),
        }

    return out


def glyph_positions(text, TM, font_size):
    """
    Produce an array of glyph positions based on font metrics.
    Uses average width for simplicity; extend with real widths later.
    """
    out = []
    cursor = np.array([0.0, 0.0, 1.0])
    adv = font_size * 0.5  # dummy width

    for ch in text:
        p = (TM @ cursor)[:2]
        out.append({"char": ch, "pos": tuple(p)})
        cursor[0] += adv

    return out


def map_charcode_to_unicode(font_dict, char):
    # If ToUnicode present
    touni = font_dict.get("/ToUnicode")
    if touni:
        # parse ToUnicode CMap here (long but doable)
        # placeholder:
        return char  

    enc = font_dict.get("/Encoding")
    if enc == "/WinAnsiEncoding":
        return winansi_to_unicode(char)
    if enc == "/MacRomanEncoding":
        return macroman_to_unicode(char)

    # Identity-H or unknown
    return char


def inspect_xobject(xobj):
    out = {
        "Subtype": xobj.get("/Subtype"),
        "Width": xobj.get("/Width"),
        "Height": xobj.get("/Height"),
        "BitsPerComponent": xobj.get("/BitsPerComponent"),
        "ColorSpace": xobj.get("/ColorSpace"),
        "Filter": xobj.get("/Filter")
    }
    return out


primitive.source_ops = [("m", pos), ("l", pos), ("S", pos)]

primitive.gs_snapshot = {
  "linewidth": gs.line_width,
  "stroke_rgb": gs.stroke_rgb,
  "fill_rgb": gs.fill_rgb,
  "CTM": gs.CTM.copy()
}

class PDFGraphBrowser:
    """
    Walks arbitrary PDF objects, printing or returning
    node information.
    """
    def __init__(self, pdf_reader):
        self.pdf = pdf_reader
        self.objects = pdf_reader.objects

    def get_obj(self, obj_id, gen=0):
        return self.objects.get((obj_id, gen))

    def describe_object(self, obj):
        out = {}

        out["type"] = type(obj).__name__
        if hasattr(obj, "keys"):
            out["dictionary"] = {k: obj[k] for k in obj.keys() if k != "/Contents"}

        if hasattr(obj, "get_data"):
            data = obj.get_data()
            out["stream_length"] = len(data)
            out["first_bytes"] = data[:40]

        # recursion: follow references
        if hasattr(obj, "keys"):
            refs = []
            for k,v in obj.items():
                if hasattr(v, "idnum"):
                    refs.append((k, v.idnum))
            out["references"] = refs

        return out

    def walk(self, obj_id, gen=0, depth=3):
        """
        Returns nested dicts representing the object tree.
        """
        obj = self.get_obj(obj_id, gen)
        if obj is None:
            return {"error": "not found"}

        node = self.describe_object(obj)

        if depth > 0 and "references" in node:
            children = {}
            for k,ref_id in node["references"]:
                child = self.walk(ref_id, 0, depth-1)
                children[k] = child
            node["children"] = children

        return node


