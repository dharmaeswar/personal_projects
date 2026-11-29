"""GraphRAG over governed insurance data products."""

from .corpus import DOCS, EVAL_QUESTIONS
from .evaluate import evaluate_all, format_table
from .graphrag import GraphRAG
from .ingest import ingest

__all__ = ["DOCS", "EVAL_QUESTIONS", "GraphRAG", "ingest", "evaluate_all", "format_table"]
