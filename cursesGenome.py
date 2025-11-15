#!/usr/bin/env python3

import curses
import sys
import re

from dataclasses import dataclass, field
from typing import List, Optional, Dict, Tuple

# ============================================================
# Data Structures
# ============================================================

@dataclass
class Feature:
    type: str
    start: int
    end: int
    name: Optional[str] = None
    product: Optional[str] = None
    strand: Optional[str] = "+"
    locations: Optional[List[Tuple[int, int]]] = None


@dataclass
class SequenceRecord:
    id: str
    description: str
    sequence: str
    features: List[Feature] = field(default_factory=list)

    @property
    def length(self):
        return len(self.sequence)

    # -------------------------------------------------------
    # Sequence utilities
    # -------------------------------------------------------

    def subseq(self, start: int, end: int) -> str:
        return self.sequence[start - 1:end]

    def reverse_complement(self) -> str:
        table = str.maketrans("ACGTNacgtn", "TGCANtgcan")
        return self.sequence.translate(table)[::-1]

    def gc_content(self, start: int = None, end: int = None) -> float:
        if start is None or end is None:
            seq = self.sequence.upper()
        else:
            seq = self.sequence[start - 1:end].upper()

        if not seq:
            return 0.0

        gc = seq.count("G") + seq.count("C")
        return gc / len(seq)

    def translate(self, frame: int = 1) -> str:
        codons = {
            "TTT":"F","TTC":"F","TTA":"L","TTG":"L",
            "CTT":"L","CTC":"L","CTA":"L","CTG":"L",
            "ATT":"I","ATC":"I","ATA":"I","ATG":"M",
            "GTT":"V","GTC":"V","GTA":"V","GTG":"V",
            "TCT":"S","TCC":"S","TCA":"S","TCG":"S",
            "CCT":"P","CCC":"P","CCA":"P","CCG":"P",
            "ACT":"T","ACC":"T","ACA":"T","ACG":"T",
            "GCT":"A","GCC":"A","GCA":"A","GCG":"A",
            "TAT":"Y","TAC":"Y","TAA":"*","TAG":"*",
            "CAT":"H","CAC":"H","CAA":"Q","CAG":"Q",
            "AAT":"N","AAC":"N","AAA":"K","AAG":"K",
            "GAT":"D","GAC":"D","GAA":"E","GAG":"E",
            "TGT":"C","TGC":"C","TGA":"*","TGG":"W",
            "CGT":"R","CGC":"R","CGA":"R","CGG":"R",
            "AGT":"S","AGC":"S","AGA":"R","AGG":"R",
            "GGT":"G","GGC":"G","GGA":"G","GGG":"G",
        }
        s = self.sequence[frame - 1:]
        protein = []
        for i in range(0, len(s), 3):
            codon = s[i:i+3]
            if len(codon) < 3:
                break
            protein.append(codons.get(codon.upper(), "X"))
        return "".join(protein)

    # -------------------------------------------------------
    # Feature lookup + navigation
    # -------------------------------------------------------

    def find_features(self, type: Optional[str] = None, name: Optional[str] = None):
        return [
            f for f in self.features
            if (type is None or f.type == type)
            and (name is None or f.name == name)
        ]

    def features_overlapping(self, start: int, end: int):
        hits = []
        for f in self.features:
            if f.start <= end and f.end >= start:
                hits.append(f)
        return hits

    def features_in_window(self, win_start: int, win_end: int):
        return self.features_overlapping(win_start, win_end)

    def next_feature_after(self, position: int) -> Optional[Feature]:
        feats = [f for f in self.features if f.start > position]
        return min(feats, key=lambda f: f.start) if feats else None

    def prev_feature_before(self, position: int) -> Optional[Feature]:
        feats = [f for f in self.features if f.end < position]
        return max(feats, key=lambda f: f.end) if feats else None

    def features_by_type(self) -> Dict[str, List[Feature]]:
        d: Dict[str, List[Feature]] = {}
        for f in self.features:
            d.setdefault(f.type, []).append(f)
        return d


# ============================================================
# Location parsing helpers
# ============================================================



def _coords(text: str) -> Tuple[int, int]:
    text = text.strip("<>")
    if ".." in text:
        a, b = text.split("..", 1)
        return _clean_int(a), _clean_int(b)
    return _clean_int(text), _clean_int(text)

# ============================================================
# Location parsing helpers (RESTORED + IMPROVED)
# ============================================================

def _clean_int(token: str) -> int:
    """
    Remove partial markers (< >) and extract digits.
    If no digits found, return 0.
    """
    token = token.strip("<>")
    m = re.search(r"(\d+)", token)
    return int(m.group(1)) if m else 0


def _parse_simple_interval(text: str) -> Tuple[int, int]:
    """
    Parse simple intervals like:
        100..200
        <100..>200
        300
    Always returns (start, end).
    """
    text = text.strip()

    if ".." not in text:
        c = _clean_int(text)
        return c, c

    left, right = text.split("..", 1)
    return _clean_int(left), _clean_int(right)


def _extract_paren(text: str, start: int) -> str:
    """
    Given a string and an index at '(',
    return the full parenthesized contents.
    """
    if text[start] != "(":
        raise ValueError("Expected '('")

    depth = 0
    for i in range(start, len(text)):
        if text[i] == "(":
            depth += 1
        elif text[i] == ")":
            depth -= 1
            if depth == 0:
                return text[start + 1:i]

    raise ValueError("Unmatched parenthesis in location")


def _split_top_level(text: str) -> List[str]:
    """
    Split on commas *only* at depth 0.
    """
    parts = []
    depth = 0
    start = 0

    for i, ch in enumerate(text):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append(text[start:i].strip())
            start = i + 1

    parts.append(text[start:].strip())
    return parts


def _parse_location(loc: str) -> Tuple[str, int, int, List[Tuple[int, int]]]:
    """
    Fully restored + improved recursive GenBank location parser.
    Handles:
        simple intervals
        complement(...)
        join(...)
        order(...)
        nested expressions
    Returns:
        strand ('+' or '-'),
        global_start,
        global_end,
        list of (start,end) segments (in feature order).
    """
    loc = loc.strip()

    # ------ complement() ------
    if loc.startswith("complement(") and loc.endswith(")"):
        inner = loc[len("complement("):-1]
        strand, start, end, segs = _parse_location(inner)
        # flip segments
        flipped = [(s, e) for (s, e) in segs]
        return "-", start, end, flipped

    # ------ join() ------
    if loc.startswith("join(") and loc.endswith(")"):
        inner = loc[len("join("):-1].strip()
        parts = _split_top_level(inner)
        segments = []
        for p in parts:
            _, s, e, segs = _parse_location(p)
            segments.extend(segs)
        return "+", min(a for a, _ in segments), max(b for _, b in segments), segments

    # ------ order() ------
    if loc.startswith("order(") and loc.endswith(")"):
        inner = loc[len("order("):-1].strip()
        parts = _split_top_level(inner)
        segments = []
        for p in parts:
            _, s, e, segs = _parse_location(p)
            segments.extend(segs)
        # order() does NOT reorder or merge segments
        return "+", min(a for a, _ in segments), max(b for _, b in segments), segments

    # ------ simple interval or single number ------
    a, b = _parse_simple_interval(loc)
    return "+", a, b, [(a, b)]


# ============================================================
# Qualifier handling
# ============================================================

def qualifier_open_quote_unclosed(text: str) -> bool:
    """
    Returns True if there is an unmatched quote count
    (odd number of quotes so far).
    """
    return text.count('"') % 2 == 1


def accumulate_qualifier(qual_accum: Dict[str, List[str]], line: str):
    """
    Correct multi-line qualifier handling:
    - supports /key="value with newlines"
    - tracks open/closed quotes
    - continuation lines preserve spaces
    """
    # Start of a new qualifier
    m = re.match(r'/([^=]+)=(.*)', line)
    if m:
        key = m.group(1)
        val = m.group(2).strip()
        # Strip paired quotes only
        if val.startswith('"') and val.endswith('"') and len(val) > 1:
            val = val[1:-1]
        qual_accum.setdefault(key, []).append(val)
        return

    # Continuation line
    if qual_accum:
        last_key = next(reversed(qual_accum))
        text = line.strip()
        if text:
            qual_accum[last_key][-1] += " " + text


def clean_qualifier_value(val: str) -> str:
    """
    Normalize multi-line values by collapsing whitespace.
    """
    return re.sub(r'\s+', ' ', val).strip()



# ============================================================
# FASTA Parsing
# ============================================================

def parse_fasta(path: str) -> SequenceRecord:
    seq_lines = []
    with open(path, "r", encoding="utf-8") as f:
        first = f.readline()
        if not first.startswith(">"):
            raise ValueError("Not a FASTA file.")
        header = first[1:].strip()
        parts = header.split(None, 1)
        seq_id = parts[0]
        seq_desc = parts[1] if len(parts) > 1 else ""
        for line in f:
            line = line.strip()
            if not line:
                continue
            if line.startswith(">"):
                raise ValueError("Multiple FASTA sequences not supported.")
            seq_lines.append(line)
    return SequenceRecord(
        id=seq_id,
        description=seq_desc,
        sequence="".join(seq_lines).upper(),
        features=[]
    )




def parse_genbank(path: str) -> SequenceRecord:
    seq_id = ""
    seq_desc = ""
    features = []
    seq_chunks = []

    in_features = False
    in_origin = False

    current_ftype = None
    current_loc = None
    qual_accum = {}
    accumulating_quoted = False

    with open(path, "r", encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.rstrip("\n")

            # LOCUS line
            if line.startswith("LOCUS"):
                parts = line.split()
                seq_id = parts[1]
                seq_desc = " ".join(parts[2:])
                continue

            # FEATURES begins
            if line.startswith("FEATURES"):
                in_features = True
                continue

            # ORIGIN begins
            if line.startswith("ORIGIN"):
                in_features = False
                in_origin = True
                continue

            # FEATURE BLOCK
            if in_features:
                # A new feature starts if chars in columns 1–5
                if line[:5].strip() != "":
                    if current_ftype:
                        features.append(
                            _finalize_feature(current_ftype, current_loc, qual_accum)
                        )
                    current_ftype = line[:15].strip()
                    current_loc = line[15:].strip()
                    qual_accum = {}
                    accumulating_quoted = False
                    continue

                # qualifier or continuation
                qline = line[15:].strip()
                if not qline:
                    continue

                # Start of new qualifier
                if qline.startswith("/"):
                    accumulate_qualifier(qual_accum, qline)
                    accumulating_quoted = qualifier_open_quote_unclosed(qline)
                else:
                    # continuation line
                    if accumulating_quoted or qual_accum:
                        accumulate_qualifier(qual_accum, qline)
                        if qualifier_open_quote_unclosed(qline):
                            accumulating_quoted = not accumulating_quoted
                continue

            # SEQUENCE BLOCK
            if in_origin:
                if line.startswith("//"):
                    break
                seq_chunks.append("".join(c for c in line if c.isalpha()).upper())
                continue

    # Final feature
    if current_ftype:
        features.append(
            _finalize_feature(current_ftype, current_loc, qual_accum)
        )

    return SequenceRecord(
        id=seq_id,
        description=seq_desc,
        sequence="".join(seq_chunks),
        features=features,
    )


def _finalize_feature(ftype: str, location: str, qual: Dict[str, List[str]]):
    strand, start, end, segments = _parse_location(location)

    name = None
    if "gene" in qual:
        name = clean_qualifier_value("; ".join(qual["gene"]))

    product = None
    if "product" in qual:
        product = clean_qualifier_value("; ".join(qual["product"]))

    return Feature(
        type=ftype,
        start=start,
        end=end,
        strand=strand,
        name=name,
        product=product,
        locations=segments,
    )



# ============================================================
# Loader
# ============================================================

def load_sequence(path: str) -> SequenceRecord:
    lower = path.lower()
    if lower.endswith((".fa", ".fasta")):
        return parse_fasta(path)
    if lower.endswith((".gb", ".gbk")):
        return parse_genbank(path)

    with open(path, "r", encoding="utf-8") as f:
        first = f.readline().rstrip()
        if first.startswith(">"):
            return parse_fasta(path)
        if first.startswith("LOCUS"):
            parts = first.split()
            if len(parts) >= 3 and parts[1].isalnum():
                return parse_genbank(path)

    raise ValueError("Unrecognized sequence format.")


# ============================================================
# Genome Browser (curses)
# ============================================================
class FrameOps:
    """
    Six-frame translation:
        1 → +1
        2 → +2
        3 → +3
        4 → -1
        5 → -2
        6 → -3
    """
    def __init__(self):
        self.frame_index = 1  # 1..6

    # ---------------------------
    # Frame navigation
    # ---------------------------
    def next_frame(self):
        self.frame_index = 1 if self.frame_index == 6 else self.frame_index + 1

    def prev_frame(self):
        self.frame_index = 6 if self.frame_index == 1 else self.frame_index - 1

    def set_frame_index(self, i):
        if 1 <= i <= 6:
            self.frame_index = i

    # ---------------------------
    # Decoding frame/strand
    # ---------------------------
    @property
    def strand(self):
        return "+" if self.frame_index in (1,2,3) else "-"

    @property
    def subframe(self):
        # returns 1,2,3 (reading offset)
        if self.frame_index in (1,2,3):
            return self.frame_index
        else:
            return self.frame_index - 3

    # ---------------------------
    # Translation logic
    # ---------------------------
    def translate_region(self, record, start, end):
        region = record.subseq(start, end)

        # reverse strand
        if self.strand == "-":
            region = self._revcomp(region)

        # apply frame shift
        offset = self.subframe - 1
        region = region[offset:]

        temp = SequenceRecord(id="tmp", description="tmp", sequence=region)
        return temp.translate(frame=1)

    def _revcomp(self, s):
        table = str.maketrans("ACGTNacgtn", "TGCANtgcan")
        return s.translate(table)[::-1]



class GenomeBrowser:
    def __init__(self, stdscr, record):
        self.stdscr = stdscr
        self.record = record
        self.pos = 1
        self.window_size = 80
        self.offset = 0
        self.mode = "sequence"
        self.selected_feature = None
        self.search_query = ""
        self.search_hits = []
        self.search_index = 0
        self.help_overlay = []
        self.multiline = False
        
        self.frameops = FrameOps()


    def run(self):
        curses.curs_set(0)
        self.stdscr.nodelay(False)
        while True:
            self.draw()
            key = self.stdscr.getch()
            if key in (ord('q'), ord('Q')):
                break
            self.handle_key(key)

    def nearest_segment_start(self, feature):
        if not feature.locations:
            return feature.start
        segments = feature.locations
        return min(segments, key=lambda seg: abs(self.pos - seg[0]))[0]

    def draw(self):
        self.stdscr.clear()
        max_y, max_x = self.stdscr.getmaxyx()

        sidebar_width = 30
        usable_width = max_x - sidebar_width
        if usable_width < 10:
            usable_width = 10  # avoid tiny windows

        # window_size is always the horizontal width
        self.window_size = usable_width

        # Header / title line
        title = f"{self.record.id}  |  Length: {self.record.length}"
        self.stdscr.addstr(0, 0, title[:usable_width], curses.A_BOLD)

        # Mode overrides
        if self.mode == "help":
            self.draw_help(max_y, max_x)
            self.stdscr.refresh()
            return
        if self.mode == "feature":
            self.draw_feature_view(max_y, usable_width)
            self.stdscr.refresh()
            return
        if self.mode in ("gc", "translation"):
            for i, line in enumerate(self.help_overlay):
                self.stdscr.addstr(i + 2, 2, line[:usable_width - 4])
            self.stdscr.refresh()
            return

        # --- FEATURE LIST ---
        feats = self.record.features_in_window(self.offset + 1,
                                               self.offset + self.window_size)
        line = 2
        for f in feats[:max_y - 10]:
            label = f"{f.type} {f.start}-{f.end} {f.name or ''}".strip()
            if f is self.selected_feature:
                self.stdscr.attron(curses.A_REVERSE)
            self.stdscr.addstr(line, 0, label[:usable_width])
            if f is self.selected_feature:
                self.stdscr.attroff(curses.A_REVERSE)
            line += 1

        # Sequence block starts immediately after features
        seq_start_y = line + 1

        # Extract visible sequence for the window
        seq = self.record.sequence[self.offset:self.offset + self.window_size]

        # Highlight matches
        if self.search_hits:
            highlighted = list(seq)
            for hit in self.search_hits:
                s = hit - 1
                e = s + len(self.search_query)
                for i in range(s - self.offset, e - self.offset):
                    if 0 <= i < len(highlighted):
                        highlighted[i] = highlighted[i].lower()
            seq = "".join(highlighted)

        # ---------- SINGLE-LINE MODE ----------
        if not self.multiline:
            # sequence on the FIRST available row after feature list
            if seq_start_y < max_y - 2:
                self.stdscr.addstr(seq_start_y, 0, seq[:usable_width])

            # cursor under sequence
            cursor_x = self.pos - 1 - self.offset
            if 0 <= cursor_x < usable_width and seq_start_y + 1 < max_y - 1:
                self.stdscr.addstr(seq_start_y + 1, cursor_x, "^")

        # ---------- MULTILINE MODE ----------
        else:
            available_rows = max_y - seq_start_y - 2
            if available_rows < 1:
                available_rows = 1

            # total window length in chars (rows * columns)
            visible_chars = available_rows * usable_width

            # adjust offset so that pos always remains inside wrapped grid
            if self.pos - 1 < self.offset:
                self.offset = (self.pos - 1)
            if self.pos - 1 >= self.offset + visible_chars:
                self.offset = (self.pos - 1) - visible_chars + 1

            # sequence block to draw
            segment = self.record.sequence[self.offset:
                                           self.offset + visible_chars]

            # render wrapped lines
            for i in range(available_rows):
                row_seq = segment[i * usable_width:(i + 1) * usable_width]
                if not row_seq:
                    break
                self.stdscr.addstr(seq_start_y + i, 0, row_seq)

            # cursor
            abs_pos = self.pos - 1 - self.offset
            if 0 <= abs_pos < len(segment):
                cy = seq_start_y + (abs_pos // usable_width)
                cx = abs_pos % usable_width
                if cy < max_y - 1:
                    self.stdscr.addstr(cy, cx, "^")


        # --- STATUS BAR ---
        status = f"pos {self.pos} | {'MULTI' if self.multiline else 'SINGLE'} | mode {self.mode}"
        if self.search_query:
            status += f" | search '{self.search_query}' ({self.search_index+1}/{len(self.search_hits)})"
        self.stdscr.addstr(max_y - 1, 0, status[:usable_width], curses.A_REVERSE)

        # --- SIDEBAR ALWAYS PRESENT ---
        sidebar_x = max_x - sidebar_width
        self.draw_help_sidebar(max_y, max_x, sidebar_x)

        self.stdscr.refresh()




    def draw_help(self, max_y, max_x):
        lines = [
            "Keys:",
            "  h/l or ←/→ : move left/right",
            "  j/k or ↓/↑ : scroll window",
            "  n/p        : next/prev feature",
            "  f          : jump to selected feature",
            "  /          : search sequence",
            "  enter      : repeat search",
            "  d          : feature detail view",
            "  g          : GC% of window",
            "  m          : multiline toggle",
            "  t          : translate window",
            "  s          : sequence mode",
            "  H          : help",
            "  q          : quit",
        ]
        for i, line in enumerate(lines):
            if i + 2 < max_y:
                self.stdscr.addstr(i + 2, 2, line[:max_x - 4])
                
    def draw_help_sidebar(self, max_y, max_x, sidebar_x):
        lines = [
            "Keys:",
            " h/l  move left/right",
            " j/k  scroll window",
            " n/p  next/prev feature",
            " f    jump to feature",
            " /    search",
            " enter repeat search",
            " d    feature view",
            " g    GC%",
            " t    translate",
            " m    multiline toggle",
            " s    sequence mode",
            " H    help screen",
            " q    quit",
            " 1-6  select translation frame (SIXFRAME)",
            " [    previous frame",
            " ]    next frame",

        ]
        for i, line in enumerate(lines):
            if i < max_y:
                self.stdscr.addstr(i, sidebar_x, line[:max_x - sidebar_x - 1])


    def draw_feature_view(self, max_y, max_x):
        if not self.selected_feature:
            self.stdscr.addstr(2, 2, "No feature selected")
            return
        f = self.selected_feature
        lines = [
            f"Type: {f.type}",
            f"Start: {f.start}",
            f"End: {f.end}",
            f"Strand: {f.strand}",
            f"Name: {f.name}",
            f"Product: {f.product}",
        ]
        for i, line in enumerate(lines):
            if i + 2 < max_y:
                self.stdscr.addstr(i + 2, 2, line[:max_x - 4])

    def handle_key(self, key):
        if key in (curses.KEY_RIGHT, ord('l')):
            self.move(1)
        elif key in (curses.KEY_LEFT, ord('h')):
            self.move(-1)
        elif key in (curses.KEY_DOWN, ord('j')):
            self.scroll_window(10)
        elif key in (curses.KEY_UP, ord('k')):
            self.scroll_window(-10)
        elif key == ord('n'):
            self.select_next_feature()
        elif key == ord('p'):
            self.select_prev_feature()
        elif key == ord('f'):
            self.jump_to_selected_feature()
        elif key == ord('H'):
            self.mode = "help"
        elif key == ord('s'):
            self.mode = "sequence"
        elif key == ord('m'):
            self.multiline = not self.multiline
        elif key == ord('d'):
            self.mode = "feature"
        elif key == ord('g'):
            self.show_gc()
        elif key == ord('t'):
            self.show_translation()
        elif key == ord('/'):
            self.prompt_search()
        elif key in (10, 13):
            self.repeat_search()
            
        # Translation frame stuff
        # be direct
        elif key == ord('1'):
            self.frameops.set_frame_index(1)
            if self.mode == "translation": self.show_translation()
        elif key == ord('2'):
            self.frameops.set_frame_index(2)
            if self.mode == "translation": self.show_translation()
        elif key == ord('3'):
            self.frameops.set_frame_index(3)
            if self.mode == "translation": self.show_translation()
        elif key == ord('4'):
            self.frameops.set_frame_index(4)
            if self.mode == "translation": self.show_translation()
        elif key == ord('5'):
            self.frameops.set_frame_index(5)
            if self.mode == "translation": self.show_translation()
        elif key == ord('6'):
            self.frameops.set_frame_index(6)
            if self.mode == "translation": self.show_translation()

        # step to it
        elif key == ord('['):
            self.frameops.prev_frame()
            if self.mode == "translation": self.show_translation()
        elif key == ord(']'):
            self.frameops.next_frame()
            if self.mode == "translation": self.show_translation()



    def move(self, delta):
        # change absolute position
        self.pos = max(1, min(self.record.length, self.pos + delta))

        # SINGLE-LINE BEHAVIOR (old behavior)
        if not self.multiline:
            if self.pos <= self.offset:
                self.offset = self.pos - 1
            if self.pos > self.offset + self.window_size:
                self.offset = self.pos - self.window_size
            return

        # MULTILINE WRAPPED BEHAVIOR
        # window = N rows * width
        max_y, max_x = self.stdscr.getmaxyx()
        sidebar_width = 30
        usable_width = max_x - sidebar_width
        available_rows = max_y - 4
        visible_chars = available_rows * usable_width

        # ensure pos is inside visible wrapped block
        if self.pos - 1 < self.offset:
            self.offset = self.pos - 1
        elif self.pos - 1 >= self.offset + visible_chars:
            self.offset = (self.pos - 1) - visible_chars + 1

    def scroll_window(self, delta):
        self.offset = max(0, min(self.record.length - self.window_size, self.offset + delta))
        if not (self.offset < self.pos <= self.offset + self.window_size):
            self.pos = self.offset + 1

    def select_next_feature(self):
        f = self.record.next_feature_after(self.pos)
        if f:
            self.selected_feature = f
            self.pos = self.nearest_segment_start(f)
            self.offset = max(0, self.pos - 1)

    def select_prev_feature(self):
        f = self.record.prev_feature_before(self.pos)
        if f:
            self.selected_feature = f
            self.pos = self.nearest_segment_start(f)
            self.offset = max(0, self.pos - 1)

    def jump_to_selected_feature(self):
        if self.selected_feature:
            self.pos = self.nearest_segment_start(self.selected_feature)
            self.offset = max(0, self.pos - 1)

    def show_gc(self):
        gc = self.record.gc_content(self.offset + 1, self.offset + self.window_size)
        self.mode = "gc"
        self.help_overlay = [f"GC% of window: {gc*100:.2f}%"]

    def show_translation(self):
        self.mode = "translation"
        start = self.offset + 1
        end   = self.offset + self.window_size

        protein = self.frameops.translate_region(self.record, start, end)

        idx = self.frameops.frame_index
        strand = self.frameops.strand
        sub = self.frameops.subframe

        self.help_overlay = [
            f"Translation: frame {idx}  ({strand}{sub})",
            protein
        ]


    def prompt_search(self):
        curses.echo()
        self.stdscr.addstr(1, 0, "/")
        self.search_query = self.stdscr.getstr(1, 1).decode("utf-8").strip()
        curses.noecho()
        self.perform_search()

    def perform_search(self):
        self.search_hits = []
        if not self.search_query:
            return
        q = self.search_query.upper()
        seq = self.record.sequence.upper()
        i = 0
        while True:
            i = seq.find(q, i)
            if i == -1:
                break
            self.search_hits.append(i + 1)
            i += 1
        self.search_index = 0
        if self.search_hits:
            self.jump_to_search_hit()

    def repeat_search(self):
        if not self.search_hits:
            return
        self.search_index = (self.search_index + 1) % len(self.search_hits)
        self.jump_to_search_hit()

    def jump_to_search_hit(self):
        pos = self.search_hits[self.search_index]
        self.pos = pos
        self.offset = max(0, pos - self.window_size // 2)


# ============================================================
# Entrypoint
# ============================================================

def main(stdscr, path):
    record = load_sequence(path)
    app = GenomeBrowser(stdscr, record)
    app.run()
    
def delver_genome_viewer(obj, ctx=None):
    """
    Delver-compatible entry point.
    Accepts:
        - path to FASTA/GenBank
        - SequenceRecord
    """
    import curses
    if isinstance(obj, SequenceRecord):
        record = obj
    else:
        record = load_sequence(obj)

    def launch(stdscr):
        app = GenomeBrowser(stdscr, record)
        app.run()

    curses.wrapper(launch)
    return ctx


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: cursesGenome.py <sequence_file>")
        sys.exit(1)
    curses.wrapper(main, sys.argv[1])

