"""Payment-message validation and file-transfer reconciliation.

Parses ISO 20022-style pain.001 payment-initiation XML and generic
MT-style structured text blocks, validates every field, and reconciles
a file of messages against a ledger extract.

All data is synthetic. This is a generic validator for the *shape* of
payment messages; it is not a SWIFT network client and claims no SWIFT
connectivity, certification, or production payment processing.
"""

from .parse import Message, parse_pain001, parse_mt_style
from .validate import ValidationError, bic_ok, iban_checksum_ok, validate_all, validate_message
from .reconcile import LedgerRow, reconcile
from .report import build_report
from .rails import RouteDecision, convert_fx, pick_rail, route_payment
from .bank_rails import (
    AccountLinkVerification,
    BankRailsError,
    OriginationLedger,
    TransferInstruction,
    build_batch,
    reconcile_ack,
)

__all__ = [
    "Message",
    "LedgerRow",
    "ValidationError",
    "bic_ok",
    "iban_checksum_ok",
    "parse_pain001",
    "parse_mt_style",
    "validate_all",
    "validate_message",
    "reconcile",
    "build_report",
    "RouteDecision",
    "convert_fx",
    "pick_rail",
    "route_payment",
    "AccountLinkVerification",
    "BankRailsError",
    "OriginationLedger",
    "TransferInstruction",
    "build_batch",
    "reconcile_ack",
]
