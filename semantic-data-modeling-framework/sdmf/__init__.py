"""Semantic Data Modeling Framework (SDMF)."""

from .catalog import Catalog
from .codegen import generate_python, generate_sql
from .dsl import DslError, parse_dsl
from .model import Entity, Field, Model
from .query import QueryError, compile_query
from .typesystem import check_record
from .verify import Finding, verify, verify_or_raise

__all__ = [
    "Catalog",
    "DslError",
    "Entity",
    "Field",
    "Finding",
    "Model",
    "QueryError",
    "check_record",
    "compile_query",
    "generate_python",
    "generate_sql",
    "parse_dsl",
    "verify",
    "verify_or_raise",
]
