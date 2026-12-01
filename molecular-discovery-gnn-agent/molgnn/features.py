"""Atom features, molecular descriptors and structural motifs.

All descriptors are approximate and computed from the parsed graph only:
no external toolkit is used. The approximations are documented where they
are made (hydrogen counts are inferred from valence, not read from the
SMILES, because the seeded strings use implicit hydrogens).
"""

import numpy as np

ATOMIC_WEIGHT = {"C": 12.011, "N": 14.007, "O": 15.999, "S": 32.06,
                 "F": 18.998, "P": 30.974, "Cl": 35.45, "Br": 79.904}
# Typical valence used only to infer implicit hydrogens for H-bond counts.
VALENCE = {"C": 4, "N": 3, "O": 2, "S": 2, "F": 1, "P": 3, "Cl": 1, "Br": 1}

FEATURE_ELEMENTS = ["C", "N", "O", "S", "X"]  # X = halogen or other


def atom_features(mol):
    """Per-atom feature matrix, shape (n_atoms, 7).

    Columns: one-hot element over [C, N, O, S, halogen/other], aromatic
    flag, degree normalised by 4.
    """
    n = len(mol)
    x = np.zeros((n, 7), dtype=np.float64)
    for idx, atom in enumerate(mol.atoms):
        el = atom["element"]
        if el in ("C", "N", "O", "S"):
            x[idx, FEATURE_ELEMENTS.index(el)] = 1.0
        else:
            x[idx, 4] = 1.0
        x[idx, 5] = 1.0 if atom["aromatic"] else 0.0
        degree = len(mol.neighbours(idx))
        x[idx, 6] = min(degree, 4) / 4.0
    return x


def adjacency(mol):
    """Row-normalised adjacency with self-loops, shape (n_atoms, n_atoms)."""
    n = len(mol)
    a = np.eye(n, dtype=np.float64)
    for i, j, _order, _ring in mol.bonds:
        a[i, j] = 1.0
        a[j, i] = 1.0
    row_sum = a.sum(axis=1, keepdims=True)
    return a / row_sum


def _implicit_hydrogens(mol, idx):
    """Hydrogens implied by valence minus the bond-order sum at an atom."""
    atom = mol.atoms[idx]
    used = sum(order for _j, order in mol.neighbours(idx))
    if atom["aromatic"]:
        # Aromatic carbon with two ring neighbours carries one hydrogen;
        # aromatic N/O in this subset (pyridine/furan-type) carry none.
        return 1 if (atom["element"] == "C" and used <= 2) else 0
    return max(0, VALENCE[atom["element"]] - used)


def descriptors(mol):
    """Six approximate molecular descriptors.

    Returns dict: mol_weight, hbd (H-bond donors), hba (H-bond
    acceptors), rotatable_bonds, aromatic_atoms, n_atoms.
    """
    mw = sum(ATOMIC_WEIGHT[a["element"]] for a in mol.atoms)
    mw += sum(_implicit_hydrogens(mol, idx) for idx in range(len(mol))) * 1.008
    hbd = 0
    hba = 0
    for idx, atom in enumerate(mol.atoms):
        if atom["element"] in ("N", "O"):
            if _implicit_hydrogens(mol, idx) > 0:
                hbd += 1
            hba += 1
    rotatable = 0
    for i, j, order, ring in mol.bonds:
        if order == 1 and not ring:
            # Single non-ring bond between two heavy atoms, neither terminal.
            if len(mol.neighbours(i)) > 1 and len(mol.neighbours(j)) > 1:
                rotatable += 1
    aromatic = sum(1 for a in mol.atoms if a["aromatic"])
    return {
        "mol_weight": round(mw, 2),
        "hbd": hbd,
        "hba": hba,
        "rotatable_bonds": rotatable,
        "aromatic_atoms": aromatic,
        "n_atoms": len(mol),
    }


def descriptor_vector(mol):
    """Descriptors as a scaled numeric vector for the baseline model."""
    d = descriptors(mol)
    return np.array([
        d["mol_weight"] / 500.0,
        d["hbd"] / 5.0,
        d["hba"] / 5.0,
        d["rotatable_bonds"] / 10.0,
        d["aromatic_atoms"] / 10.0,
        d["n_atoms"] / 20.0,
    ], dtype=np.float64)


def has_anilino_motif(mol):
    """True when a non-aromatic (exocyclic amine) nitrogen is bonded to an
    aromatic carbon — the anilino pattern. Ring nitrogens (aromatic 'n',
    as in pyridine) do NOT count: they are part of the ring, not an amine
    substituent on it."""
    for idx, atom in enumerate(mol.atoms):
        if atom["element"] == "C" and atom["aromatic"]:
            for j, _order in mol.neighbours(idx):
                if mol.atoms[j]["element"] == "N" and not mol.atoms[j]["aromatic"]:
                    return True
    return False


def has_carbonyl_motif(mol):
    """True when a carbon is double-bonded to an oxygen atom."""
    for idx, atom in enumerate(mol.atoms):
        if atom["element"] == "C":
            for j, order in mol.neighbours(idx):
                if order == 2 and mol.atoms[j]["element"] == "O":
                    return True
    return False


def potency_label(mol):
    """Seeded labelling rule: potent (1) only with BOTH motifs.

    The rule is a local structural pattern: an exocyclic amine nitrogen
    on an aromatic ring (the anilino pattern) AND a carbonyl group. A
    descriptor-only model cannot separate it cleanly (e.g. benzamide and
    acetanilide share the same donor/acceptor counts but differ on the
    anilino motif); a message-passing model can, because it sees which
    atoms are bonded to which."""
    return 1 if (has_anilino_motif(mol) and has_carbonyl_motif(mol)) else 0
