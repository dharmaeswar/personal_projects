from molgnn.data import LIBRARY, load_library, stratified_split
from molgnn.features import (atom_features, descriptor_vector, descriptors,
                             has_anilino_motif, has_carbonyl_motif,
                             potency_label)
from molgnn.smiles import parse_smiles


def test_library_all_parse_and_labelled():
    rows = load_library()
    assert len(rows) == len(LIBRARY) == 72
    assert sum(r["label"] for r in rows) >= 15  # positives exist, not all
    assert sum(r["label"] for r in rows) <= 25
    assert sum(1 for r in rows if r["noisy"]) == 3


def test_motifs_separate_benzamide_from_acetanilide():
    benzamide = parse_smiles("O=C(N)c1ccccc1")
    acetanilide = parse_smiles("CC(=O)Nc1ccccc1")
    assert has_carbonyl_motif(benzamide) and not has_anilino_motif(benzamide)
    assert has_carbonyl_motif(acetanilide) and has_anilino_motif(acetanilide)
    assert potency_label(benzamide) == 0
    assert potency_label(acetanilide) == 1


def test_aniline_only_one_motif():
    aniline = parse_smiles("Nc1ccccc1")
    assert has_anilino_motif(aniline) and not has_carbonyl_motif(aniline)
    assert potency_label(aniline) == 0


def test_ring_nitrogen_is_not_anilino():
    # Isonicotinic acid: pyridine ring nitrogen + carbonyl, but no
    # exocyclic amine on the ring, so the anilino motif is absent.
    acid = parse_smiles("O=C(O)c1ccncc1")
    assert not has_anilino_motif(acid)
    assert has_carbonyl_motif(acid)
    assert potency_label(acid) == 0
    # Caffeine: only ring nitrogens, so also not anilino despite carbonyls.
    caffeine = parse_smiles("Cn1cnc2c1c(=O)n(C)c(=O)n2C")
    assert not has_anilino_motif(caffeine)
    assert potency_label(caffeine) == 0


def test_ethanol_descriptors():
    d = descriptors(parse_smiles("CCO"))
    assert d["mol_weight"] == 46.07
    assert d["hbd"] == 1
    assert d["hba"] == 1
    assert d["n_atoms"] == 3


def test_atom_features_shape_and_values():
    mol = parse_smiles("CC(=O)N")
    x = atom_features(mol)
    assert x.shape == (4, 7)
    assert x[0, 0] == 1.0  # carbon one-hot
    assert x[2, 2] == 1.0  # oxygen one-hot
    assert x[3, 1] == 1.0  # nitrogen one-hot
    assert x.sum(axis=1).min() >= 1.0


def test_descriptor_vector_length():
    assert len(descriptor_vector(parse_smiles("c1ccccc1"))) == 6


def test_split_stratified_and_complete():
    rows = load_library()
    splits = stratified_split(rows)
    total = sum(len(v) for v in splits.values())
    assert total == len(rows)
    for part in splits.values():
        assert 0 < sum(r["label"] for r in part) < len(part)
    assert len(splits["train"]) >= len(splits["val"])
    assert len(splits["test"]) >= 5


def test_split_deterministic():
    rows = load_library()
    a = stratified_split(rows)
    b = stratified_split(rows)
    assert [r["smiles"] for r in a["test"]] == [r["smiles"] for r in b["test"]]
