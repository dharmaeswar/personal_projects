# Molecular Discovery GNN Agent

A message-passing graph neural network (GNN) for molecular property
prediction, wrapped in an agentic co-scientist workflow that screens
virtual candidates and only releases claims a reviewer can ground in
computed results. Built as a portfolio project for a Merck Senior
Specialist, Data Science / Modeling & Informatics application (deep
learning for molecular discovery, agentic AI, computational chemistry).

**Honest note:** all 72 molecules are invented teaching structures
(common textbook fragments combined into plausible drug-like SMILES);
labels come from a documented structural rule, not from real assays.
No real compounds, no real Merck data, no RDKit, no PyTorch, no JAX:
the SMILES parser, the descriptors and the GNN are written from scratch
in NumPy, and the agents are deterministic rule-based code — no LLM is
called. This is a demo of the modelling pipeline, the agentic workflow
and the evaluation, not a claim of real drug-discovery research.

## The problem

A molecular-design team needs to rank new candidate molecules before
synthesis. A descriptor-only model (molecular weight, donor/acceptor
counts) cannot tell acetanilide from benzamide: both have one donor and
one acceptor, but only acetanilide carries the anilino motif this screen
is built on. A message-passing network sees which atoms are bonded to
which, so it can learn the local structural pattern — and an agentic
workflow around it (plan, model, validate, review) keeps the screening
honest: every released claim must match a computed number, and nothing
is released without a human approval gate.

## What it does

- **SMILES parsing** (`molgnn/smiles.py`) — a minimal parser for the
  organic subset used here (C N O S F P Cl Br, aromatic c n o s,
  bonds `- = #`, branches, ring digits). Unsupported syntax raises
  `ValueError` instead of guessing.
- **Features** (`molgnn/features.py`) — per-atom features (element
  one-hot, aromatic flag, degree), row-normalised adjacency with
  self-loops, six approximate descriptors (molecular weight, H-bond
  donors/acceptors, rotatable bonds, aromatic atoms, heavy-atom count),
  and the two structural motifs: an exocyclic amine nitrogen on an
  aromatic carbon (anilino pattern; ring nitrogens do not count) and a
  carbonyl group.
- **Labels** (`molgnn/data.py`) — potent (1) only when BOTH motifs are
  present; 3 of the 72 rule labels are flipped with a fixed seed so the
  task is not trivially separable. 21 of 72 molecules are potent.
  Stratified split: train 44 / val 14 / test 14.
- **GNN** (`molgnn/gnn.py`) — two rounds of neighbour message passing,
  mean readout, a two-layer MLP head, binary cross-entropy, Adam;
  gradients are analytic and checked against finite differences in the
  tests. A descriptor-only logistic regression is the baseline.
- **Evaluation** (`molgnn/evaluate.py`) — accuracy, ROC-AUC, confusion
  counts. The headline number is a 3-seed ensemble (mean predicted
  probability): single-seed test accuracy varies (0.929 / 0.500 /
  0.786 on 14 held-out molecules), so the ensemble is the stable,
  honest headline.
- **Agentic workflow** (`molgnn/agent.py`) — planner (screening plan +
  acceptance bar 0.60), modeler (trains the ensemble, scores a
  12-molecule virtual library), validator (held-out metrics vs the bar,
  calibration gap), reviewer (rejects any claim whose numbers are not
  in the computed results). Tool calls are traced; findings release
  only after `--approve`.

## Run it

```bash
python run_evaluation.py   # GNN ensemble vs descriptor baseline
python run_discovery.py            # findings held for human review
python run_discovery.py --approve  # human approval gate: release findings
python -m pytest -q                # 29 tests
```

## Results (seeded synthetic library, Dec 1, 2026)

| system | test accuracy | test ROC-AUC | TP | TN | FP | FN |
|---|---|---|---|---|---|---|
| GNN ensemble (3 seeds) | 0.786 | 0.725 | 3 | 8 | 2 | 1 |
| Descriptor baseline | 0.643 | 0.725 | 0 | 9 | 1 | 4 |

Top virtual candidate: `CC(=O)Nc1ccncc1C` (methyl pyridyl acetamide),
mean predicted potency 0.909 ± 0.058 over 3 seeds. The reviewer kept
all 3 drafted claims and rejected 0. See `evaluation_report.txt` and
`screening_report.txt` after a run.

## Skills used

Only skills Dharma has verified: Python, NumPy, statistics, data
validation, PyTest, Git. No PyTorch, JAX, RDKit, LangChain or
LangGraph experience is claimed — the GNN and the agents are built
from scratch, and the gap is flagged honestly in the application
notes. No computational-chemistry or drug-discovery domain experience
is claimed either: the molecules are synthetic and the labels are a
documented teaching rule.

## Files

- `molgnn/smiles.py` — minimal SMILES parser
- `molgnn/features.py` — atom features, descriptors, motifs
- `molgnn/data.py` — seeded 72-molecule library and stratified split
- `molgnn/gnn.py` — message-passing GNN (NumPy) + descriptor baseline
- `molgnn/evaluate.py` — accuracy, ROC-AUC, confusion counts
- `molgnn/agent.py` — planner / modeler / validator / reviewer agents
- `run_discovery.py`, `run_evaluation.py` — entry points
- `tests/` — pytest suite (29 tests)
