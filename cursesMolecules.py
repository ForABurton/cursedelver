#!/usr/bin/env python3
import curses
import math
from typing import List, Tuple
import os


import math
import re
from typing import List, Tuple, Dict, Set, Optional
from collections import defaultdict, deque

# Try to import RDKit
try:
    from rdkit import Chem
    from rdkit.Chem import AllChem
    HAS_RDKIT = True
except ImportError:
    HAS_RDKIT = False


class Atom:
    """Represents an atom in a molecule."""
    def __init__(self, element: str, idx: int):
        self.element = element
        self.idx = idx
        self.x = 0.0
        self.y = 0.0
        self.neighbors: List[int] = []
        self.aromatic = False
        self.charge = 0
        self.implicit_h = 0
    
    def __repr__(self):
        return f"Atom({self.element}{self.idx}, pos=({self.x:.2f}, {self.y:.2f}))"


class Bond:
    """Represents a bond between two atoms."""
    def __init__(self, begin_idx: int, end_idx: int, bond_type: str = 'SINGLE'):
        self.begin_idx = begin_idx
        self.end_idx = end_idx
        self.bond_type = bond_type  # 'SINGLE', 'DOUBLE', 'TRIPLE', 'AROMATIC'
        self.aromatic = False
    
    def __repr__(self):
        return f"Bond({self.begin_idx}-{self.end_idx}, {self.bond_type})"


class Molecule:
    """Represents a molecule with atoms and bonds."""
    def __init__(self):
        self.atoms: List[Atom] = []
        self.bonds: List[Bond] = []
        self.bond_map: Dict[Tuple[int, int], Bond] = {}
    
    def add_atom(self, element: str) -> int:
        """Add an atom and return its index."""
        idx = len(self.atoms)
        atom = Atom(element, idx)
        self.atoms.append(atom)
        return idx
    
    def add_bond(self, begin_idx: int, end_idx: int, bond_type: str = 'SINGLE'):
        """Add a bond between two atoms."""
        bond = Bond(begin_idx, end_idx, bond_type)
        self.bonds.append(bond)
        self.bond_map[(begin_idx, end_idx)] = bond
        self.bond_map[(end_idx, begin_idx)] = bond
        self.atoms[begin_idx].neighbors.append(end_idx)
        self.atoms[end_idx].neighbors.append(begin_idx)
    
    def get_bond(self, idx1: int, idx2: int) -> Optional[Bond]:
        """Get bond between two atoms."""
        return self.bond_map.get((idx1, idx2))


class SMILESParser:
    """
    Parser for SMILES strings.
    
    Limitations:
    - Limited stereochemistry support
    - No complex bracket atoms features
    - Basic aromatic detection
    """
    
    ORGANIC_SUBSET = {'B', 'C', 'N', 'O', 'P', 'S', 'F', 'Cl', 'Br', 'I'}
    
    def __init__(self, smiles: str):
        self.smiles = smiles
        self.mol = Molecule()
        self.pos = 0
        self.current_atom = None
        self.ring_closures: Dict[int, int] = {}
        self.branch_stack: List[int] = []
    
    def parse(self) -> Molecule:
        """Parse SMILES string into Molecule object."""
        if not self.smiles:
            return self.mol
        
        self.current_atom = self._parse_atom()
        
        while self.pos < len(self.smiles):
            char = self.smiles[self.pos]
            
            if char.isdigit():
                self._handle_ring_closure(int(char))
            elif char == '(':
                self.branch_stack.append(self.current_atom)
                self.pos += 1
            elif char == ')':
                if self.branch_stack:
                    self.current_atom = self.branch_stack.pop()
                self.pos += 1
            elif char in '=#':
                # Bond specification (=, #, etc)
                bond_type = self._parse_bond()
                prev_atom = self.current_atom
                self.current_atom = self._parse_atom()
                if prev_atom is not None and self.current_atom is not None:
                    self.mol.add_bond(prev_atom, self.current_atom, bond_type)
            else:
                # Next atom
                prev_atom = self.current_atom
                self.current_atom = self._parse_atom()
                if prev_atom is not None and self.current_atom is not None:
                    self.mol.add_bond(prev_atom, self.current_atom, 'SINGLE')
        
        self._detect_aromaticity()
        return self.mol
    
    def _parse_atom(self) -> Optional[int]:
        """Parse an atom from current position."""
        if self.pos >= len(self.smiles):
            return None
        
        char = self.smiles[self.pos]
        
        # Bracket atom [...]
        if char == '[':
            return self._parse_bracket_atom()
        
        # Organic subset
        if char.isupper():
            element = char
            self.pos += 1
            
            # Check for two-letter element (Cl, Br, etc)
            if self.pos < len(self.smiles) and self.smiles[self.pos].islower():
                element += self.smiles[self.pos]
                self.pos += 1
            
            idx = self.mol.add_atom(element)
            if char.islower():
                self.mol.atoms[idx].aromatic = True
            return idx
        
        # Aromatic atom (lowercase)
        if char.islower():
            element = char.upper()
            self.pos += 1
            idx = self.mol.add_atom(element)
            self.mol.atoms[idx].aromatic = True
            return idx
        
        return None
    
    def _parse_bracket_atom(self) -> int:
        """Parse bracket atom specification [...]."""
        self.pos += 1  # skip [
        
        # Simple bracket atom parsing (element only for now)
        element = ''
        while self.pos < len(self.smiles) and self.smiles[self.pos] != ']':
            if self.smiles[self.pos].isalpha():
                element += self.smiles[self.pos]
            self.pos += 1
        
        self.pos += 1  # skip ]
        
        if element:
            return self.mol.add_atom(element)
        return self.mol.add_atom('C')
    
    def _parse_bond(self) -> str:
        """Parse bond type."""
        char = self.smiles[self.pos]
        self.pos += 1
        
        if char == '=':
            return 'DOUBLE'
        elif char == '#':
            return 'TRIPLE'
        return 'SINGLE'
    
    def _handle_ring_closure(self, ring_num: int):
        """Handle ring closure digit."""
        if ring_num in self.ring_closures:
            # Close the ring
            other_atom = self.ring_closures[ring_num]
            self.mol.add_bond(self.current_atom, other_atom, 'SINGLE')
            del self.ring_closures[ring_num]
        else:
            # Open ring
            self.ring_closures[ring_num] = self.current_atom
        
        self.pos += 1
    
    def _detect_aromaticity(self):
        """Basic aromatic ring detection."""
        # NOTE: This is very simplified. RDKit does sophisticated detection.
        rings = self._find_rings()
        
        for ring in rings:
            if len(ring) in [5, 6]:  # Common aromatic ring sizes
                all_aromatic = all(self.mol.atoms[i].aromatic for i in ring)
                if all_aromatic:
                    # Mark bonds as aromatic
                    for i in range(len(ring)):
                        idx1 = ring[i]
                        idx2 = ring[(i + 1) % len(ring)]
                        bond = self.mol.get_bond(idx1, idx2)
                        if bond:
                            bond.aromatic = True
    
    def _find_rings(self) -> List[List[int]]:
        """Find all rings in the molecule using DFS."""
        rings = []
        visited = set()
        
        def dfs(node, parent, path):
            visited.add(node)
            path.append(node)
            
            for neighbor in self.mol.atoms[node].neighbors:
                if neighbor == parent:
                    continue
                if neighbor in path:
                    # Found a ring
                    ring_start = path.index(neighbor)
                    ring = path[ring_start:]
                    if len(ring) >= 3:
                        rings.append(ring[:])
                elif neighbor not in visited:
                    dfs(neighbor, node, path)
            
            path.pop()
        
        for i, atom in enumerate(self.mol.atoms):
            if i not in visited:
                dfs(i, -1, [])
        
        return rings


class CoordinateGenerator:
    """
    Generate 2D coordinates for molecules.
    
    Limitations:
    - Simple force-directed layout (not as sophisticated as RDKit)
    - Ring templates only for common sizes (5, 6, 7 atoms)
    - No bridged/spiro system handling
    - Basic overlap resolution
    - May produce sub-optimal layouts for complex molecules
    """
    
    BOND_LENGTH = 1.5
    
    def __init__(self, mol: Molecule):
        self.mol = mol
        self.placed: Set[int] = set()
    
    def generate_2d_coords(self):
        """Generate 2D coordinates for all atoms."""
        if not self.mol.atoms:
            return
        
        # Find and place rings first
        rings = self._find_all_rings()
        
        for ring in rings:
            if not any(idx in self.placed for idx in ring):
                self._place_ring(ring)
        
        # Place remaining atoms via BFS
        if self.placed:
            self._place_remaining_atoms()
        else:
            # No rings, start with first atom
            self.mol.atoms[0].x = 0
            self.mol.atoms[0].y = 0
            self.placed.add(0)
            self._place_remaining_atoms()
        
        # Optimize layout
        self._optimize_layout(iterations=50)
        
        # Center the molecule
        self._center_molecule()
    
    def _find_all_rings(self) -> List[List[int]]:
        """Find all rings using DFS."""
        rings = []
        visited_edges = set()
        
        def dfs(node, parent, path, path_set):
            for neighbor in self.mol.atoms[node].neighbors:
                if neighbor == parent:
                    continue
                
                edge = tuple(sorted([node, neighbor]))
                if edge in visited_edges:
                    continue
                
                if neighbor in path_set:
                    # Found ring
                    ring_start = path.index(neighbor)
                    ring = path[ring_start:]
                    if 3 <= len(ring) <= 8:
                        rings.append(ring[:])
                        # Mark edges as visited
                        for i in range(len(ring)):
                            e = tuple(sorted([ring[i], ring[(i+1) % len(ring)]]))
                            visited_edges.add(e)
                else:
                    visited_edges.add(edge)
                    path.append(neighbor)
                    path_set.add(neighbor)
                    dfs(neighbor, node, path, path_set)
                    path.pop()
                    path_set.remove(neighbor)
        
        for i in range(len(self.mol.atoms)):
            dfs(i, -1, [i], {i})
        
        return rings
    
    def _place_ring(self, ring: List[int]):
        """Place a ring using a template."""
        n = len(ring)
        
        # Calculate regular polygon
        angle_step = 2 * math.pi / n
        radius = self.BOND_LENGTH / (2 * math.sin(math.pi / n))
        
        # Center position (try to place near already placed atoms if any)
        center_x, center_y = 0.0, 0.0
        if self.placed:
            # Place near existing structure
            placed_atoms = [self.mol.atoms[i] for i in self.placed]
            center_x = sum(a.x for a in placed_atoms) / len(placed_atoms)
            center_y = sum(a.y for a in placed_atoms) / len(placed_atoms)
            center_y += radius + self.BOND_LENGTH
        
        # Place atoms in ring
        for i, atom_idx in enumerate(ring):
            angle = i * angle_step
            self.mol.atoms[atom_idx].x = center_x + radius * math.cos(angle)
            self.mol.atoms[atom_idx].y = center_y + radius * math.sin(angle)
            self.placed.add(atom_idx)
    
    def _place_remaining_atoms(self):
        """Place atoms not in rings using BFS from placed atoms."""
        queue = deque(self.placed)
        
        while queue:
            current_idx = queue.popleft()
            current = self.mol.atoms[current_idx]
            
            unplaced_neighbors = [n for n in current.neighbors if n not in self.placed]
            
            if not unplaced_neighbors:
                continue
            
            # Calculate placement angles
            placed_neighbors = [n for n in current.neighbors if n in self.placed]
            
            # Determine base angle
            if placed_neighbors:
                # Average angle to placed neighbors
                angles = []
                for n_idx in placed_neighbors:
                    n = self.mol.atoms[n_idx]
                    angle = math.atan2(n.y - current.y, n.x - current.x)
                    angles.append(angle)
                
                base_angle = sum(angles) / len(angles) + math.pi
            else:
                base_angle = 0
            
            # Place unplaced neighbors
            angle_step = 2 * math.pi / (len(unplaced_neighbors) + len(placed_neighbors))
            
            for i, neighbor_idx in enumerate(unplaced_neighbors):
                angle = base_angle + i * angle_step
                neighbor = self.mol.atoms[neighbor_idx]
                neighbor.x = current.x + self.BOND_LENGTH * math.cos(angle)
                neighbor.y = current.y + self.BOND_LENGTH * math.sin(angle)
                self.placed.add(neighbor_idx)
                queue.append(neighbor_idx)
    
    def _optimize_layout(self, iterations: int = 50):
        """
        Simple force-directed layout optimization.
        
        NOTE: This is much simpler than RDKit's optimizer.
        - Uses basic spring and repulsion forces
        - No sophisticated angle constraints
        - May not converge optimally for complex structures
        """
        for _ in range(iterations):
            forces = [(0.0, 0.0) for _ in self.mol.atoms]
            
            # Repulsive forces between all atom pairs
            for i, atom1 in enumerate(self.mol.atoms):
                for j, atom2 in enumerate(self.mol.atoms):
                    if i >= j:
                        continue
                    
                    dx = atom2.x - atom1.x
                    dy = atom2.y - atom1.y
                    dist = math.sqrt(dx*dx + dy*dy)
                    
                    if dist < 0.1:
                        dist = 0.1
                    
                    # Repulsive force (inverse square)
                    force = 0.1 / (dist * dist)
                    fx = -force * dx / dist
                    fy = -force * dy / dist
                    
                    forces[i] = (forces[i][0] + fx, forces[i][1] + fy)
                    forces[j] = (forces[j][0] - fx, forces[j][1] - fy)
            
            # Spring forces along bonds
            for bond in self.mol.bonds:
                atom1 = self.mol.atoms[bond.begin_idx]
                atom2 = self.mol.atoms[bond.end_idx]
                
                dx = atom2.x - atom1.x
                dy = atom2.y - atom1.y
                dist = math.sqrt(dx*dx + dy*dy)
                
                if dist < 0.1:
                    continue
                
                # Spring force (Hooke's law)
                force = 0.1 * (dist - self.BOND_LENGTH)
                fx = force * dx / dist
                fy = force * dy / dist
                
                forces[bond.begin_idx] = (forces[bond.begin_idx][0] + fx, 
                                         forces[bond.begin_idx][1] + fy)
                forces[bond.end_idx] = (forces[bond.end_idx][0] - fx,
                                       forces[bond.end_idx][1] - fy)
            
            # Apply forces
            for i, atom in enumerate(self.mol.atoms):
                atom.x += forces[i][0] * 0.1
                atom.y += forces[i][1] * 0.1
    
    def _center_molecule(self):
        """Center molecule at origin."""
        if not self.mol.atoms:
            return
        
        center_x = sum(a.x for a in self.mol.atoms) / len(self.mol.atoms)
        center_y = sum(a.y for a in self.mol.atoms) / len(self.mol.atoms)
        
        for atom in self.mol.atoms:
            atom.x -= center_x
            atom.y -= center_y


class MoleculeRenderer:
    """
    Main interface for rendering molecules from SMILES.
    
    Automatically uses RDKit if available, otherwise falls back to
    pure Python implementation.
    """
    
    @staticmethod
    def from_smiles(smiles: str, use_rdkit: bool = True) -> Molecule:
        """
        Parse SMILES and generate 2D coordinates.
        
        Args:
            smiles: SMILES string
            use_rdkit: Use RDKit if available (default True)
        
        Returns:
            Molecule object with 2D coordinates
        """
        if HAS_RDKIT and use_rdkit:
            return MoleculeRenderer._from_smiles_rdkit(smiles)
        else:
            return MoleculeRenderer._from_smiles_fallback(smiles)
    
    @staticmethod
    def _from_smiles_rdkit(smiles: str) -> Molecule:
        """Use RDKit to parse and generate coordinates."""
        rdkit_mol = Chem.MolFromSmiles(smiles)
        if rdkit_mol is None:
            raise ValueError(f"Invalid SMILES: {smiles}")
        
        AllChem.Compute2DCoords(rdkit_mol)
        
        # Convert to our Molecule format
        mol = Molecule()
        
        # Add atoms
        for atom in rdkit_mol.GetAtoms():
            idx = mol.add_atom(atom.GetSymbol())
            mol.atoms[idx].aromatic = atom.GetIsAromatic()
        
        # Add bonds
        for bond in rdkit_mol.GetBonds():
            bond_type_map = {
                Chem.BondType.SINGLE: 'SINGLE',
                Chem.BondType.DOUBLE: 'DOUBLE',
                Chem.BondType.TRIPLE: 'TRIPLE',
                Chem.BondType.AROMATIC: 'AROMATIC'
            }
            bond_type = bond_type_map.get(bond.GetBondType(), 'SINGLE')
            mol.add_bond(bond.GetBeginAtomIdx(), bond.GetEndAtomIdx(), bond_type)
        
        # Get coordinates
        conformer = rdkit_mol.GetConformer()
        for i, atom in enumerate(mol.atoms):
            pos = conformer.GetAtomPosition(i)
            atom.x = pos.x
            atom.y = pos.y
        
        return mol
    
    @staticmethod
    def _from_smiles_fallback(smiles: str) -> Molecule:
        """Use fallback pure Python implementation."""
        parser = SMILESParser(smiles)
        mol = parser.parse()
        
        coord_gen = CoordinateGenerator(mol)
        coord_gen.generate_2d_coords()
        
        return mol
    
    @staticmethod
    def get_coords_array(mol: Molecule) -> List[Tuple[float, float]]:
        """Get coordinates as list of (x, y) tuples."""
        return [(atom.x, atom.y) for atom in mol.atoms]
    
    @staticmethod
    def get_structure_dict(mol: Molecule) -> Dict:
        """Get complete structure as dictionary."""
        atoms = [
            {
                'idx': atom.idx,
                'element': atom.element,
                'x': atom.x,
                'y': atom.y,
                'aromatic': atom.aromatic
            }
            for atom in mol.atoms
        ]
        
        bonds = [
            {
                'begin_idx': bond.begin_idx,
                'end_idx': bond.end_idx,
                'bond_type': bond.bond_type,
                'aromatic': bond.aromatic
            }
            for bond in mol.bonds
        ]
        
        return {'atoms': atoms, 'bonds': bonds}


# --- ASCII rendering ---
ASCII_BOND_SINGLE = '-'
ASCII_BOND_DOUBLE = '='
ASCII_BOND_TRIPLE = '#'
ASCII_ATOM_MAP = {
    'C': 'C', 'O': 'O', 'N': 'N', 'H': 'H', 'S': 'S',
    'F': 'F', 'Cl': 'Cl', 'Br': 'Br', 'I': 'I', 'P': 'P'
}
SCALE = 4  # Characters per bond length unit

def render_molecule_ascii(stdscr, mol: Molecule):
    stdscr.clear()
    h, w = stdscr.getmaxyx()

    # Map coordinates to screen space
    coords = [(int(atom.x * SCALE + w // 2), int(atom.y * SCALE + h // 2)) for atom in mol.atoms]

    # Draw bonds first
    for bond in mol.bonds:
        x0, y0 = coords[bond.begin_idx]
        x1, y1 = coords[bond.end_idx]

        dx = x1 - x0
        dy = y1 - y0
        steps = max(abs(dx), abs(dy))
        if steps == 0:
            continue
        for i in range(steps + 1):
            xi = int(x0 + dx * i / steps)
            yi = int(y0 + dy * i / steps)
            try:
                if bond.bond_type == 'SINGLE':
                    stdscr.addch(yi, xi, ASCII_BOND_SINGLE)
                elif bond.bond_type == 'DOUBLE':
                    stdscr.addch(yi, xi, ASCII_BOND_DOUBLE)
                elif bond.bond_type == 'TRIPLE':
                    stdscr.addch(yi, xi, ASCII_BOND_TRIPLE)
                elif bond.aromatic:
                    stdscr.addch(yi, xi, ':')
            except curses.error:
                pass

    # Draw atoms on top
    for atom, (x, y) in zip(mol.atoms, coords):
        label = ASCII_ATOM_MAP.get(atom.element, atom.element[0])
        try:
            stdscr.addstr(y, x, label)
        except curses.error:
            pass

    stdscr.refresh()



def load_mol_file(path: str):

    with open(path, "r") as f:
        lines = f.read().splitlines()

    # Detect V3000 block
    if any("V3000" in line for line in lines):
        return _parse_mol_v3000(lines)
    else:
        return _parse_mol_v2000(lines)
        
        
def _parse_mol_v2000(lines: List[str]) -> Molecule:
    if len(lines) < 4:
        raise ValueError("Invalid MOL V2000 file: too short.")

    mol = Molecule()

    # Counts line
    cnt = lines[3]
    try:
        atom_count = int(cnt[0:3])
        bond_count = int(cnt[3:6])
    except:
        raise ValueError(f"Invalid V2000 counts line: {cnt}")

    atom_start = 4
    atom_end = atom_start + atom_count
    bond_start = atom_end
    bond_end = bond_start + bond_count

    # -------- Atoms --------
    for i in range(atom_start, atom_end):
        line = lines[i]

        x = float(line[0:10])
        y = float(line[10:20])
        symbol = line[31:34].strip()

        atom_idx = mol.add_atom(symbol)
        atom = mol.atoms[atom_idx]
        atom.x = x
        atom.y = y

        charge_code = int(line[36:39])
        radical_code = int(line[39:42])  # seldom used
        hcount_code = int(line[42:45]) if len(line) >= 45 else 0

        # Charges (MDL table)
        charge_map = {
            0: 0,
            1: 3,
            2: 2,
            3: 1,
            4: 0,
            5: -1,
            6: -2,
            7: -3
        }

        atom.charge = charge_map.get(charge_code, 0)

        if radical_code == 1:
            atom.radical = "doublet"
        elif radical_code == 2:
            atom.radical = "singlet"
        elif radical_code == 3:
            atom.radical = "triplet"

        atom.implicit_h = hcount_code

    # -------- Bonds --------
    for i in range(bond_start, bond_end):
        line = lines[i]

        a1 = int(line[0:3]) - 1
        a2 = int(line[3:6]) - 1
        btype = int(line[6:9])
        flags = int(line[9:12])  # stereo / aromaticity

        if btype == 1:
            bond_type = "SINGLE"
        elif btype == 2:
            bond_type = "DOUBLE"
        elif btype == 3:
            bond_type = "TRIPLE"
        elif btype == 4:
            bond_type = "AROMATIC"
            mol.atoms[a1].aromatic = True
            mol.atoms[a2].aromatic = True
        else:
            bond_type = "SINGLE"

        b = mol.add_bond(a1, a2, bond_type)
        if btype == 4:
            b.aromatic = True

    return mol


def _parse_mol_v3000(lines: List[str]) -> Molecule:
    mol = Molecule()

    atoms_started = False
    bonds_started = False

    for line in lines:
        line = line.strip()

        # Enter/exit ATOM block
        if "BEGIN ATOM" in line:
            atoms_started = True
            continue
        if "END ATOM" in line:
            atoms_started = False
            continue

        # Enter/exit BOND block
        if "BEGIN BOND" in line:
            bonds_started = True
            continue
        if "END BOND" in line:
            bonds_started = False
            continue

        # ---------- Parse ATOM ----------
        if atoms_started and line.startswith("M  V30"):
            parts = line.split()

            # M V30 IDX SYMBOL X Y Z [properties...]
            idx = int(parts[2]) - 1
            symbol = parts[3]
            x = float(parts[4])
            y = float(parts[5])
            # z = float(parts[6])  # ignored

            actual_idx = mol.add_atom(symbol)
            atom = mol.atoms[actual_idx]
            atom.x = x
            atom.y = y

            # Additional fields: CHG=, MAP=, HCOUNT=
            for p in parts:
                if p.startswith("CHG="):
                    atom.charge = int(p.split("=")[1])
                if p.startswith("HCOUNT="):
                    atom.implicit_h = int(p.split("=")[1])
                if p.startswith("RAD="):
                    r = p.split("=")[1]
                    atom.radical = r

        # ---------- Parse BOND ----------
        if bonds_started and line.startswith("M  V30"):
            parts = line.split()

            # M  V30 IDX TYPE A1 A2 [props...]
            btype = int(parts[3])
            a1 = int(parts[4]) - 1
            a2 = int(parts[5]) - 1

            if btype == 1:
                bond_type = "SINGLE"
            elif btype == 2:
                bond_type = "DOUBLE"
            elif btype == 3:
                bond_type = "TRIPLE"
            elif btype == 4:
                bond_type = "AROMATIC"
                mol.atoms[a1].aromatic = True
                mol.atoms[a2].aromatic = True
            else:
                bond_type = "SINGLE"

            b = mol.add_bond(a1, a2, bond_type)
            if btype == 4:
                b.aromatic = True

    return mol

def load_molecule(path_or_smiles: str) -> Molecule:
    """
    Load molecule from SMILES or MOL file.
    Uses RDKit if available; otherwise uses pure-Python V2000/V3000 parser.
    """

    # Case: existing file
    if os.path.exists(path_or_smiles) and path_or_smiles.lower().endswith(".mol"):
        # Try RDKit first
        if HAS_RDKIT:
            try:
                from rdkit import Chem
                from rdkit.Chem import AllChem
                rdkit_mol = Chem.MolFromMolFile(path_or_smiles, removeHs=False)
                if rdkit_mol:
                    if rdkit_mol.GetNumConformers() == 0:
                        AllChem.Compute2DCoords(rdkit_mol)
                    mol = Molecule()
                    # copy atoms
                    for atom in rdkit_mol.GetAtoms():
                        idx = mol.add_atom(atom.GetSymbol())
                        mol.atoms[idx].aromatic = atom.GetIsAromatic()
                    # copy bonds
                    bond_type_map = {
                        Chem.BondType.SINGLE: "SINGLE",
                        Chem.BondType.DOUBLE: "DOUBLE",
                        Chem.BondType.TRIPLE: "TRIPLE",
                        Chem.BondType.AROMATIC: "AROMATIC",
                    }
                    for bond in rdkit_mol.GetBonds():
                        bt = bond_type_map.get(bond.GetBondType(), "SINGLE")
                        mol.add_bond(bond.GetBeginAtomIdx(), bond.GetEndAtomIdx(), bt)
                    # coords
                    conf = rdkit_mol.GetConformer()
                    for i, atom in enumerate(mol.atoms):
                        pos = conf.GetAtomPosition(i)
                        atom.x = pos.x
                        atom.y = pos.y
                    return mol
            except Exception:
                pass  # fall back to pure Python parser

        # Fallback: pure Python V2000/V3000 parser
        return load_mol_file(path_or_smiles)

    # Otherwise treat input as SMILES
    return MoleculeRenderer.from_smiles(path_or_smiles)


# --- Interactive viewer ---
def molecule_viewer(stdscr, entries: List[str]):
    curses.curs_set(0)
    index = 0
    num = len(entries)

    while True:
        stdscr.clear()
        entry = entries[index]
        try:
            mol = load_molecule(entry)
        except Exception as e:
            stdscr.addstr(0, 0, f"Error loading: {entry} ({e})")
            stdscr.refresh()
            key = stdscr.getch()
            if key in (ord('q'), 27):
                break
            else:
                index = (index + 1) % num
                continue

        render_molecule_ascii(stdscr, mol)

        # Status bar
        h, w = stdscr.getmaxyx()
        status = f"[{index+1}/{num}] {entry}  - Arrows: next/prev, q: quit"
        try:
            stdscr.addstr(h-1, 0, status[:w-1])
        except curses.error:
            pass

        key = stdscr.getch()
        if key in (ord('q'), 27):
            break
        elif key in (curses.KEY_RIGHT, ord('d')):
            index = (index + 1) % num
        elif key in (curses.KEY_LEFT, ord('a')):
            index = (index - 1) % num


# --- Entry point ---
if __name__ == '__main__':
    import sys

    # Default molecules
    entries = [
        'CCO',           # ethanol SMILES
        'c1ccccc1',      # benzene SMILES
    ]

    # Append MOL files from command line
    if len(sys.argv) > 1:
        entries = sys.argv[1:]

    curses.wrapper(molecule_viewer, entries)


# --- ASCII rendering ---
ASCII_BOND_SINGLE = '-'
ASCII_BOND_DOUBLE = '='
ASCII_BOND_TRIPLE = '#'
ASCII_ATOM_MAP = {
    'C': 'C', 'O': 'O', 'N': 'N', 'H': 'H', 'S': 'S',
    'F': 'F', 'Cl': 'Cl', 'Br': 'Br', 'I': 'I', 'P': 'P'
}
SCALE = 4  # Characters per bond length unit

def render_molecule_ascii(stdscr, mol: Molecule):
    stdscr.clear()
    h, w = stdscr.getmaxyx()

    # Map coordinates to screen space
    coords = [(int(atom.x * SCALE + w // 2), int(atom.y * SCALE + h // 2)) for atom in mol.atoms]

    # Draw bonds first
    for bond in mol.bonds:
        x0, y0 = coords[bond.begin_idx]
        x1, y1 = coords[bond.end_idx]

        dx = x1 - x0
        dy = y1 - y0
        steps = max(abs(dx), abs(dy))
        if steps == 0:
            continue
        for i in range(steps + 1):
            xi = int(x0 + dx * i / steps)
            yi = int(y0 + dy * i / steps)
            try:
                if bond.bond_type == 'SINGLE':
                    stdscr.addch(yi, xi, ASCII_BOND_SINGLE)
                elif bond.bond_type == 'DOUBLE':
                    stdscr.addch(yi, xi, ASCII_BOND_DOUBLE)
                elif bond.bond_type == 'TRIPLE':
                    stdscr.addch(yi, xi, ASCII_BOND_TRIPLE)
                elif bond.aromatic:
                    stdscr.addch(yi, xi, ':')
            except curses.error:
                pass

    # Draw atoms on top
    for atom, (x, y) in zip(mol.atoms, coords):
        label = ASCII_ATOM_MAP.get(atom.element, atom.element[0])
        try:
            stdscr.addstr(y, x, label)
        except curses.error:
            pass

    stdscr.refresh()





# --- Interactive viewer ---
def molecule_viewer(stdscr, entries: List[str]):
    curses.curs_set(0)
    index = 0
    num = len(entries)

    while True:
        stdscr.clear()
        entry = entries[index]
        try:
            mol = load_molecule(entry)
        except Exception as e:
            stdscr.addstr(0, 0, f"Error loading: {entry} ({e})")
            stdscr.refresh()
            key = stdscr.getch()
            if key in (ord('q'), 27):
                break
            else:
                index = (index + 1) % num
                continue

        render_molecule_ascii(stdscr, mol)

        # Status bar
        h, w = stdscr.getmaxyx()
        status = f"[{index+1}/{num}] {entry}  - Arrows: next/prev, q: quit"
        try:
            stdscr.addstr(h-1, 0, status[:w-1])
        except curses.error:
            pass

        key = stdscr.getch()
        if key in (ord('q'), 27):
            break
        elif key in (curses.KEY_RIGHT, ord('d')):
            index = (index + 1) % num
        elif key in (curses.KEY_LEFT, ord('a')):
            index = (index - 1) % num

def delver_molecule_viewer(obj, ctx=None):
    """
    Delver-compatible entry point.
    Accepts either:
        - Molecule object
        - SMILES string
        - MOL file path
    """
    import curses

    if isinstance(obj, Molecule):
        entries = [obj]
    else:
        entries = [obj]

    def launch(stdscr):
        molecule_viewer(stdscr, entries)

    curses.wrapper(launch)
    return ctx


# --- Entry point ---
if __name__ == '__main__':
    import sys

    # Default molecules
    entries = [
        'CCO',           # ethanol SMILES
        'c1ccccc1',      # benzene SMILES
    ]

    # Append MOL files from command line
    if len(sys.argv) > 1:
        entries = sys.argv[1:]

    curses.wrapper(molecule_viewer, entries)

