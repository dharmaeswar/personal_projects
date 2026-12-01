import pytest

from molgnn.smiles import Molecule, parse_smiles


def test_ethanol_atoms_and_bonds():
    mol = parse_smiles("CCO")
    assert len(mol) == 3
    assert [a["element"] for a in mol.atoms] == ["C", "C", "O"]
    assert mol.has_bond(0, 1, 1)
    assert mol.has_bond(1, 2, 1)


def test_benzene_aromatic_ring():
    mol = parse_smiles("c1ccccc1")
    assert len(mol) == 6
    assert all(a["aromatic"] for a in mol.atoms)
    assert len(mol.bonds) == 6
    assert all(b[3] for b in mol.bonds if b[0] == 0 and b[1] == 5)


def test_acetanilide_branch_and_double_bond():
    mol = parse_smiles("CC(=O)Nc1ccccc1")
    assert len(mol) == 10
    # C(=O): atom 1 double-bonded to O (atom 2)
    assert mol.has_bond(1, 2, 2)
    # Amide N (atom 3) bonded to aromatic carbon
    assert mol.has_bond(3, 4, 1)
    assert mol.atoms[4]["aromatic"]


def test_two_letter_elements():
    mol = parse_smiles("Clc1ccc(NC(C)=O)cc1")
    assert mol.atoms[0]["element"] == "Cl"
    assert len(mol) == 11


def test_caffeine_fused_rings_parse():
    mol = parse_smiles("Cn1cnc2c1c(=O)n(C)c(=O)n2C")
    assert len(mol) == 14
    assert all(a["element"] in ("C", "N", "O") for a in mol.atoms)


def test_sulfonamide_branches():
    mol = parse_smiles("O=S(=O)(N)c1ccccc1")
    assert len(mol) == 10
    assert mol.has_bond(0, 1, 2)


def test_invalid_smiles_raise():
    for bad in ("", "C(", "C)", "c1ccccc", "CZ", "C==C", "1CC"):
        with pytest.raises(ValueError):
            parse_smiles(bad)


def test_neighbours_symmetric():
    mol = parse_smiles("CC(=O)N")
    assert {j for j, _ in mol.neighbours(1)} == {0, 2, 3}
