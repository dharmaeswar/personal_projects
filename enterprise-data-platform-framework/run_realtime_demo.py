"""Seeded demo of the real-time unified customer view service.

Streams synthetic product events (tax / accounting / credit) through
the Kafka-style partitioned log, materializes one profile per customer
in the DynamoDB-style store, archives raw events to the S3-style
object store, then serves reads and prints the health snapshot.
No real Kafka/AWS service is called; all data is synthetic.
"""
import json

from data_platform.realtime_service import UnifiedCustomerView


def main() -> None:
    view = UnifiedCustomerView(partitions=4, sla_seconds=60.0)
    products = ["tax", "accounting", "credit"]
    for n in range(300):
        view.ingest(f"cust-{n % 50}", products[n % 3],
                    {"seq": n, "synthetic": True}, event_id=f"evt-{n}")
    # A retried producer event must be dropped, not double-applied.
    view.ingest("cust-0", "tax", {"seq": 0}, event_id="evt-0")
    consumed = view.materialize(max_records=1000)
    sample = view.get_customer("cust-0")
    print(f"materialized={consumed} duplicates_dropped="
          f"{view.stats['duplicates_dropped']}")
    print("cust-0 unified profile:")
    print(json.dumps(sample, indent=2, sort_keys=True, default=str))
    print("health:")
    print(json.dumps(view.health(), indent=2, sort_keys=True, default=str))


if __name__ == "__main__":
    main()
