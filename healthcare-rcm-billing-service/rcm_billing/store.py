"""In-memory store: claims, remittances, invoices, and published events."""

from __future__ import annotations

from .models import Claim, Invoice, RemittanceLine


class Store:
    def __init__(self):
        self.claims: dict[str, Claim] = {}
        self.remittances: list[RemittanceLine] = []
        self.invoices: dict[str, Invoice] = {}
        self._invoice_counter = 0

    def save_claim(self, claim: Claim) -> None:
        self.claims[claim.claim_id] = claim

    def save_remittance(self, remittance: RemittanceLine) -> None:
        self.remittances.append(remittance)

    def next_invoice_id(self) -> str:
        self._invoice_counter += 1
        return f"INV-{self._invoice_counter:06d}"

    def save_invoice(self, invoice: Invoice) -> None:
        self.invoices[invoice.invoice_id] = invoice
