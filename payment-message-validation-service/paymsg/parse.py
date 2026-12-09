"""Parsers for two structured payment-message formats.

1. ISO 20022-style pain.001 XML (customer credit-transfer initiation).
   Parsed with xml.etree; namespace-agnostic so sample files stay readable.
2. Generic MT-style text blocks: colon-tagged fields such as ``:20:``,
   ``:32A:``, ``:50K:``, ``:59:``. This mirrors the *shape* of legacy
   MT103-style messages for validation practice only; it is not a SWIFT
   network message and is never sent anywhere.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation


@dataclass
class Message:
    """One payment instruction, normalised from either input format."""

    msg_id: str = ""
    source_format: str = ""  # "pain001" or "mt-style"
    value_date: str = ""  # YYYY-MM-DD
    currency: str = ""
    amount: Decimal | None = None
    debtor_iban: str = ""
    debtor_bic: str = ""
    creditor_iban: str = ""
    creditor_bic: str = ""
    creditor_name: str = ""
    remittance: str = ""
    raw: str = ""
    parse_errors: list = field(default_factory=list)


def _local(tag: str) -> str:
    return tag.split("}")[-1]


def _find_local(elem, tag: str):
    """First descendant whose local name matches, ignoring namespaces."""
    for el in elem.iter():
        if _local(el.tag) == tag:
            return el
    return None


def _text(elem, tag):
    child = _find_local(elem, tag)
    return (child.text or "").strip() if child is not None else ""


def parse_pain001(xml_text: str) -> list[Message]:
    """Parse an ISO 20022-style pain.001 document into Messages."""
    messages: list[Message] = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        bad = Message(source_format="pain001", raw=xml_text)
        bad.parse_errors.append(f"XML parse error: {exc}")
        return [bad]
    # Debtor account/agent live on the PmtInf level, outside each transaction.
    for pmt in root.iter():
        if _local(pmt.tag) != "PmtInf":
            continue
        debtor_iban = _iban_near(pmt, "DbtrAcct")
        debtor_bic = _bic_near(pmt, "DbtrAgt")
        for tx in pmt.iter():
            if _local(tx.tag) != "CdtTrfTxInf":
                continue
            messages.append(_parse_tx(tx, debtor_iban, debtor_bic, xml_text))
    if not messages:
        bad = Message(source_format="pain001", raw=xml_text)
        bad.parse_errors.append("no CdtTrfTxInf transactions found")
        messages.append(bad)
    return messages


def _parse_tx(tx, debtor_iban: str, debtor_bic: str, xml_text: str) -> Message:
    msg = Message(source_format="pain001", raw=xml_text)
    msg.msg_id = _text(tx, "InstrId") or _text(tx, "EndToEndId")
    amt_el = _find_local(tx, "InstdAmt")
    if amt_el is not None:
        msg.currency = (amt_el.get("Ccy") or "").strip()
        try:
            msg.amount = Decimal((amt_el.text or "").strip())
        except InvalidOperation:
            msg.parse_errors.append(f"bad amount: {amt_el.text!r}")
    msg.value_date = _text(tx, "ReqdExctnDt")
    msg.debtor_iban = debtor_iban
    msg.creditor_iban = _iban_near(tx, "CdtrAcct")
    msg.debtor_bic = debtor_bic
    msg.creditor_bic = _bic_near(tx, "CdtrAgt")
    msg.creditor_name = _name_near(tx, "Cdtr")
    msg.remittance = _text(tx, "Ustrd") or _text(tx, "RmtInf")
    return msg


def _iban_near(tx, block_tag: str) -> str:
    for block in tx.iter():
        if block.tag.split("}")[-1] != block_tag:
            continue
        for el in block.iter():
            if el.tag.split("}")[-1] == "IBAN" and (el.text or "").strip():
                return el.text.strip()
    return ""


def _bic_near(tx, block_tag: str) -> str:
    for block in tx.iter():
        if block.tag.split("}")[-1] != block_tag:
            continue
        for el in block.iter():
            if el.tag.split("}")[-1] == "BICFI" and (el.text or "").strip():
                return el.text.strip()
    return ""


def _name_near(tx, block_tag: str) -> str:
    for block in tx.iter():
        if block.tag.split("}")[-1] != block_tag:
            continue
        for el in block.iter():
            if el.tag.split("}")[-1] == "Nm" and (el.text or "").strip():
                return el.text.strip()
    return ""


_TAG_RE = re.compile(r"^:(\d{2}[A-Z]?):(.*)$")


def parse_mt_style(text: str) -> list[Message]:
    """Parse generic MT-style ``:tag:value`` blocks into Messages.

    Blocks are separated by a ``{1:`` header line or a blank line.
    Supported tags: 20 (reference), 32A (value date + currency + amount),
    50K (ordering customer / debtor IBAN), 52A (debtor BIC), 57A
    (creditor BIC), 59 (beneficiary IBAN + name), 70 (remittance).
    """
    messages: list[Message] = []
    blocks = [b for b in re.split(r"\n\s*\n", text.strip()) if b.strip()]
    for block in blocks:
        msg = Message(source_format="mt-style", raw=block)
        fields: dict[str, list[str]] = {}
        current = None
        for line in block.splitlines():
            m = _TAG_RE.match(line.strip())
            if m:
                current = m.group(1)
                fields.setdefault(current, []).append(m.group(2).strip())
            elif current:
                fields[current][-1] += " " + line.strip()
        msg.msg_id = _first(fields, "20")
        amt = _first(fields, "32A")
        if amt:
            parsed = _parse_32a(amt)
            if parsed is None:
                msg.parse_errors.append(f"bad :32A: field: {amt!r}")
            else:
                msg.value_date, msg.currency, msg.amount = parsed
        msg.debtor_iban = _iban_in(_first(fields, "50K"))
        msg.debtor_bic = _first(fields, "52A")
        msg.creditor_bic = _first(fields, "57A")
        ben = _first(fields, "59")
        msg.creditor_iban = _iban_in(ben)
        msg.creditor_name = re.sub(r"\s+", " ", ben.replace(msg.creditor_iban, "")).strip("/ ").strip()
        msg.remittance = _first(fields, "70")
        messages.append(msg)
    return messages


def _first(fields: dict, tag: str) -> str:
    vals = fields.get(tag)
    return vals[0] if vals else ""


def _parse_32a(value: str):
    """``:32A:`` is YYMMDD + 3-letter currency + amount with comma decimal."""
    m = re.match(r"^(\d{6})([A-Z]{3})([0-9,]+)$", value.replace(" ", ""))
    if not m:
        return None
    yymmdd, ccy, raw_amt = m.groups()
    try:
        amount = Decimal(raw_amt.replace(",", "."))
    except InvalidOperation:
        return None
    date = f"20{yymmdd[0:2]}-{yymmdd[2:4]}-{yymmdd[4:6]}"
    return date, ccy, amount


def _iban_in(text: str) -> str:
    m = re.search(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b", text or "")
    return m.group(0) if m else ""
