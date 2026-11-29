"""Data-contract loading and validation for the annuity data product."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import ValidationError

from .models import DataContract
from .store import contract_json_path


def load_data_contract(path: Path | None = None) -> DataContract:
    """Load and Pydantic-validate the product's data contract.

    Raises ValidationError if the contract is malformed — a bad contract
    must never be served.
    """
    raw = json.loads((path or contract_json_path()).read_text())
    return DataContract(**raw)


def validate_contract_dict(raw: dict) -> DataContract:
    return DataContract(**raw)


__all__ = ["load_data_contract", "validate_contract_dict", "ValidationError"]
