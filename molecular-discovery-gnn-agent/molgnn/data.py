"""Seeded synthetic compound library.

All 72 SMILES are invented teaching molecules (common textbook fragments
combined into plausible drug-like strings). None is a real measured
compound, none carries a real assay value, and no external data is used:
the label comes from the documented structural rule in features.py, with
a small seeded noise flip so the task is not trivially separable.
"""

import numpy as np

from .features import potency_label
from .smiles import parse_smiles

# (SMILES, plain-language note). Labels are computed from the structure,
# never hand-assigned, so the table cannot drift from the rule.
LIBRARY = [
    ("Nc1ccccc1", "aniline"),
    ("CC(=O)Nc1ccccc1", "acetanilide"),
    ("O=C(O)c1ccccc1", "benzoic acid"),
    ("O=C(N)c1ccccc1", "benzamide"),
    ("O=C(N)Nc1ccccc1", "phenylurea"),
    ("Oc1ccccc1", "phenol"),
    ("Cc1ccccc1", "toluene"),
    ("O=S(=O)(N)c1ccccc1", "benzenesulfonamide"),
    ("Nc1ccc(S(N)(=O)=O)cc1", "sulfanilamide"),
    ("CC(=O)Oc1ccccc1C(=O)O", "aspirin-like ester acid"),
    ("Cn1cnc2c1c(=O)n(C)c(=O)n2C", "caffeine"),
    ("Nc1ccncc1", "4-aminopyridine"),
    ("CC(=O)Nc1ccncc1", "N-(pyridin-4-yl)acetamide"),
    ("O=C(O)Cc1ccccc1", "phenylacetic acid"),
    ("CC(=O)NCCc1ccccc1", "N-phenethylacetamide"),
    ("Fc1ccc(N)cc1", "4-fluoroaniline"),
    ("CC(=O)Nc1ccc(F)cc1", "4-fluoroacetanilide"),
    ("O=C(O)c1ccc(N)cc1", "4-aminobenzoic acid"),
    ("Clc1ccc(NC(C)=O)cc1", "4-chloroacetanilide"),
    ("COc1ccc(N)cc1", "4-anisidine"),
    ("CC(=O)Nc1ccc(OC)cc1", "phenacetin-like amide"),
    ("Nc1ccc(O)cc1", "4-aminophenol"),
    ("O=C(Nc1ccccc1)N", "phenylurea variant"),
    ("c1ccccc1", "benzene"),
    ("Cc1ccc(C)cc1", "p-xylene"),
    ("O=S(=O)(O)c1ccccc1", "benzenesulfonic acid"),
    ("CNc1ccccc1", "N-methylaniline"),
    ("CC(=O)N(C)c1ccccc1", "N-methylacetanilide"),
    ("CCO", "ethanol"),
    ("CCN", "ethylamine"),
    ("CC(=O)O", "acetic acid"),
    ("CC(=O)N", "acetamide"),
    ("CCC(=O)O", "propionic acid"),
    ("CC(C)CC(=O)O", "isovaleric acid"),
    ("CN(C)C", "trimethylamine"),
    ("O=C(O)CCN", "beta-alanine"),
    ("NC(=O)CCN", "beta-alaninamide"),
    ("CC(=O)NCCO", "N-(2-hydroxyethyl)acetamide"),
    ("C1CCCCC1", "cyclohexane"),
    ("C1CCNCC1", "piperidine"),
    ("O=C1CCCC1", "cyclopentanone"),
    ("O=C(N)CC(=O)O", "malonamic acid"),
    ("CC(C)(C)NC(=O)C", "N-tert-butylacetamide"),
    ("CN1CCCCC1", "N-methylpiperidine"),
    ("CC(=O)NC(C)C(=O)O", "N-acetylalanine"),
    ("NC(=O)c1ccncc1", "isonicotinamide"),
    ("CC(=O)Nc1ccc(C)cc1", "4-methylacetanilide"),
    ("O=C(O)c1ccncc1", "isonicotinic acid"),
    ("COc1ccccc1", "anisole"),
    ("Nc1ccc(C)cc1", "p-toluidine"),
    ("CC(=O)Nc1ccc(N)cc1", "p-aminoacetanilide"),
    ("O=C(O)c1ccc(Cl)cc1", "4-chlorobenzoic acid"),
    ("CC(=O)Nc1ccc(C(C)C)cc1", "isopropyl acetanilide"),
    ("O=C(N)c1ccc(O)cc1", "4-hydroxybenzamide"),
    ("Nc1ccc(Cl)cc1", "4-chloroaniline"),
    ("CC(=O)Nc1ccc(CC)cc1", "ethyl acetanilide"),
    ("O=S(=O)(N)Nc1ccccc1", "phenylsulfamide"),
    ("CC(=O)Nc1ccc(S(C))cc1", "methylthio acetanilide"),
    ("O=C(O)CCc1ccccc1", "phenylpropanoic acid"),
    ("CC(=O)Nc1ccc(C#N)cc1", "cyano acetanilide"),
    ("Nc1ccccc1C", "o-toluidine"),
    ("CC(=O)Nc1ccccc1O", "o-hydroxyacetanilide"),
    ("O=C(N)Nc1ccc(C)cc1", "tolylurea"),
    ("Fc1ccccc1", "fluorobenzene"),
    ("CC(=O)Oc1ccccc1", "phenyl acetate"),
    ("O=C(O)c1ccccc1N", "2-aminobenzoic acid"),
    ("CC(=O)NCC", "N-ethylacetamide"),
    ("O=C(O)CC(=O)O", "malonic acid"),
    ("CC(C)N", "isopropylamine"),
    ("CC(=O)CC", "butanone"),
    ("OCCO", "ethylene glycol"),
    ("CCNCC", "diethylamine"),
]

# Seeded label noise: 3 of the 48 rule labels are flipped, fixed by seed.
NOISE_SEED = 7
NOISE_FLIPS = 3


def load_library():
    """Return a list of dicts: smiles, note, mol, label (0/1)."""
    rng = np.random.default_rng(NOISE_SEED)
    flip_idx = set(rng.choice(len(LIBRARY), size=NOISE_FLIPS, replace=False).tolist())
    rows = []
    for i, (smiles, note) in enumerate(LIBRARY):
        mol = parse_smiles(smiles)
        label = potency_label(mol)
        if i in flip_idx:
            label = 1 - label
        rows.append({"smiles": smiles, "note": note, "mol": mol,
                     "label": label, "noisy": i in flip_idx})
    return rows


def stratified_split(rows, seed=42, train_frac=0.6, val_frac=0.2):
    """Stratified train/val/test split, deterministic for a fixed seed."""
    rng = np.random.default_rng(seed)
    out = {"train": [], "val": [], "test": []}
    for label in (0, 1):
        pool = [r for r in rows if r["label"] == label]
        order = rng.permutation(len(pool))
        pool = [pool[k] for k in order]
        n = len(pool)
        n_train = int(round(n * train_frac))
        n_val = int(round(n * val_frac))
        out["train"].extend(pool[:n_train])
        out["val"].extend(pool[n_train:n_train + n_val])
        out["test"].extend(pool[n_train + n_val:])
    for key in out:
        out[key] = [r for r in rows if r in out[key]]
    return out
