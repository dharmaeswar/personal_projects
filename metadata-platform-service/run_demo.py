"""End-to-end demo: metadata templates, instances, lineage, events, search.

All content is synthetic and seeded here. Run with:
    python3 run_demo.py
"""
from metadata_platform.schemas import FieldDef
from metadata_platform.service import MetadataPlatformService


def main():
    svc = MetadataPlatformService()

    contract = svc.define_template("Contract", [
        FieldDef("counterparty", "string", required=True),
        FieldDef("status", "enum", required=True,
                 enum_values=("draft", "approved", "expired")),
        FieldDef("amount", "number", required=True),
        FieldDef("expiry", "date"),
    ])
    invoice = svc.define_template("Invoice", [
        FieldDef("vendor", "string", required=True),
        FieldDef("amount", "number", required=True),
        FieldDef("paid", "boolean", required=True),
    ])
    print(f"templates: Contract v{contract.version}, Invoice v{invoice.version}")

    svc.apply_metadata("file_msa_acme", "Contract", {
        "counterparty": "Acme Corp", "status": "approved",
        "amount": 120000, "expiry": "2027-06-30",
    }, owner="legal")
    svc.apply_metadata("file_invoice_1042", "Invoice", {
        "vendor": "Acme Corp", "amount": 42000, "paid": False,
    }, owner="finance")
    svc.apply_metadata("file_invoice_1043", "Invoice", {
        "vendor": "Globex", "amount": 8500, "paid": True,
    }, owner="finance")
    # Re-apply: a new instance version, history kept.
    svc.apply_metadata("file_msa_acme", "Contract", {
        "counterparty": "Acme Corp", "status": "approved",
        "amount": 125000, "expiry": "2027-06-30",
    }, owner="legal")
    print("applied 4 metadata instances (3 objects, 1 update)")

    # Lineage: an extract job reads the contract; a report derives from it.
    svc.add_lineage("file_msa_acme", "job_extract_terms",
                    source_kind="file", derived_kind="job")
    svc.add_lineage("job_extract_terms", "report_q4_obligations",
                    source_kind="job", derived_kind="dataset")
    print("lineage: file_msa_acme -> job_extract_terms -> report_q4_obligations")

    # At-least-once redelivery: the same event id is accepted once.
    first = svc.events.append("evt-redeliver-1", "object:file_msa_acme",
                              "instance_updated", {"template": "Contract"})
    second = svc.events.append("evt-redeliver-1", "object:file_msa_acme",
                               "instance_updated", {"template": "Contract"})
    print(f"redelivered event: first={first}, second={second} (duplicate ignored)")

    print("search 'acme':", [
        r["object_id"] for r in svc.search("acme")])
    print("search template=Invoice, paid=False:",
          [r["object_id"] for r in svc.search("", template="Invoice",
                                              field="paid", value=False)])
    print("upstream of report_q4_obligations:",
          [n for n, _, _ in svc.lineage.upstream("report_q4_obligations")])
    print("downstream of file_msa_acme (change impact):",
          [n for n, _, _ in svc.lineage.downstream("file_msa_acme")])
    print("health:", svc.health())


if __name__ == "__main__":
    main()
