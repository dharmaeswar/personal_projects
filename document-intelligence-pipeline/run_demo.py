"""End-to-end demo: generate documents, run the pipeline, print results."""

from docintel import evaluation, run_batch
from docintel.documents import generate_documents
from docintel.registry import Registry


def main():
    docs = generate_documents(seed=7, count=5)
    results, quarantined, index, report = run_batch(
        docs, version="v1",
        config={"layout": "rule-based detector v1",
                "extraction": "pattern + table v1",
                "retrieval": "tf-idf v1"})
    print(f"documents: {report['documents']}  "
          f"pages: {report['pages']}  "
          f"quarantined: {report['quarantined']}")
    print(f"extraction  precision {report['extraction']['precision']}  "
          f"recall {report['extraction']['recall']}  "
          f"F1 {report['extraction']['f1']}")
    print(f"mean layout accuracy: {report['mean_layout_accuracy']}")
    print(f"throughput: {report.get('pages_per_second', 0)} pages/sec")
    for proc in results:
        missing = proc.scores["missing"]
        wrong = proc.scores["wrong"]
        print(f"  {proc.document.doc_id} {proc.document.doc_type}: "
              f"F1 {proc.scores['f1']} fields {len(proc.fields)}/"
              f"{len(proc.document.ground_truth)}"
              + (f" missing={missing}" if missing else "")
              + (f" wrong={wrong}" if wrong else ""))
    for q in quarantined:
        print(f"  quarantined {q['doc_id']}: {q['reason']}")
    hits = index.search("Meridian Bancorp revenue", top_k=3)
    print("search 'Meridian Bancorp revenue':",
          [(d, round(s, 3)) for d, s in hits])
    relevant = {"doc-01", "doc-04"}
    print("retrieval precision@3:",
          evaluation.retrieval_precision_at_k(hits, relevant, k=3))
    registry = Registry()
    registry.register("v1", report["config"], report["extraction"])
    registry.promote("v1")
    print("registry production version:",
          registry.production().version,
          registry.production().metrics)


if __name__ == "__main__":
    main()
