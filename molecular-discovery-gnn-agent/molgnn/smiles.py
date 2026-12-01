"""Minimal SMILES parser (documented subset).

Supports the organic subset used by the seeded compound library:
elements C N O S F P Cl Br, aromatic c n o s, bonds - = #, branches (),
and ring closures with digits 1-9. Bracket atoms, charges, stereochemistry
and '%' ring numbers are NOT supported and raise ValueError.

The parser is deliberately small and explicit: this project is a
demonstration of a molecular modelling pipeline, not a cheminformatics
toolkit, and it does not claim RDKit behaviour.
"""

ELEMENTS = {"C", "N", "O", "S", "F", "P", "Cl", "Br"}
AROMATIC = {"c": "C", "n": "N", "o": "O", "s": "S"}

BOND_ORDER = {"-": 1, "=": 2, "#": 3, ":": 1}


class Molecule:
    """A parsed molecule: atoms and bonds.

    atoms: list of dicts with keys element (str), aromatic (bool).
    bonds: list of (i, j, order, ring_closure) with i < j, order 1/2/3,
    ring_closure True when the bond closes a ring digit.
    """

    def __init__(self, atoms, bonds):
        self.atoms = atoms
        self.bonds = bonds

    def __len__(self):
        return len(self.atoms)

    def neighbours(self, idx):
        out = []
        for i, j, order, _ring in self.bonds:
            if i == idx:
                out.append((j, order))
            elif j == idx:
                out.append((i, order))
        return out

    def has_bond(self, i, j, order=None):
        for a, b, o, _ring in self.bonds:
            if {a, b} == {i, j} and (order is None or o == order):
                return True
        return False


def parse_smiles(smiles):
    """Parse a SMILES string in the supported subset into a Molecule."""
    if not smiles:
        raise ValueError("empty SMILES")
    atoms = []
    bonds = []
    # stack of atom indices for branch points; current atom index
    stack = []
    current = None
    pending_bond = None  # bond order for the next atom (None = default)
    ring_open = {}  # digit -> (atom index, bond order)
    i = 0
    n = len(smiles)
    while i < n:
        ch = smiles[i]
        if ch == "(":
            if current is None:
                raise ValueError("branch with no preceding atom in %r" % smiles)
            stack.append(current)
            i += 1
        elif ch == ")":
            if not stack:
                raise ValueError("unbalanced ')' in %r" % smiles)
            current = stack.pop()
            i += 1
        elif ch in "-=#:":
            if pending_bond is not None:
                raise ValueError("two bond symbols in a row in %r" % smiles)
            pending_bond = BOND_ORDER[ch]
            i += 1
        elif ch.isdigit():
            if current is None:
                raise ValueError("ring digit with no preceding atom in %r" % smiles)
            digit = ch
            if digit in ring_open:
                other, bond = ring_open.pop(digit)
                order = pending_bond if pending_bond is not None else bond
                bonds.append((min(other, current), max(other, current), order, True))
                pending_bond = None
            else:
                ring_open[digit] = (current, pending_bond if pending_bond is not None else 1)
                pending_bond = None
            i += 1
        elif ch.isalpha():
            if ch.islower():
                if ch not in AROMATIC:
                    raise ValueError("unsupported aromatic atom %r in %r" % (ch, smiles))
                element, aromatic = AROMATIC[ch], True
                token = ch
            else:
                two = smiles[i:i + 2]
                if two in ("Cl", "Br"):
                    element, aromatic, token = two, False, two
                elif ch in ELEMENTS:
                    element, aromatic, token = ch, False, ch
                else:
                    raise ValueError("unsupported atom %r in %r" % (ch, smiles))
            idx = len(atoms)
            atoms.append({"element": element, "aromatic": aromatic})
            if current is not None:
                if pending_bond is not None:
                    order = pending_bond
                elif atoms[current]["aromatic"] and aromatic:
                    order = 1
                else:
                    order = 1
                bonds.append((min(current, idx), max(current, idx), order, False))
                pending_bond = None
            current = idx
            i += len(token)
        else:
            raise ValueError("unsupported character %r in %r" % (ch, smiles))
    if stack:
        raise ValueError("unbalanced '(' in %r" % smiles)
    if ring_open:
        raise ValueError("unclosed ring digit(s) in %r" % smiles)
    if pending_bond is not None:
        raise ValueError("trailing bond symbol in %r" % smiles)
    return Molecule(atoms, bonds)
