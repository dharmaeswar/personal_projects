"""In-memory Kafka-style broker.

Mirrors the Kafka operations the role uses: topics partitioned by a
key (here patient_id), producers appending with offsets, consumer
groups tracking committed offsets per partition, lag, and a
dead-letter queue for records that fail processing after retries.
No real Kafka cluster is involved.
"""

from collections import defaultdict


class BrokerError(Exception):
    pass


class Topic:
    """One topic with N partitions; records are lists of (offset, record)."""

    def __init__(self, name, partitions=3):
        self.name = name
        self.partitions = partitions
        self._data = [[] for _ in range(partitions)]
        self._dlq = []

    def partition_for(self, key):
        return hash(key) % self.partitions

    def produce(self, key, value):
        partition = self.partition_for(key)
        offset = len(self._data[partition])
        self._data[partition].append((offset, {"key": key, "value": value}))
        return partition, offset

    def fetch(self, partition, offset, max_records=100):
        return self._data[partition][offset:offset + max_records]

    def end_offset(self, partition):
        return len(self._data[partition])

    def send_to_dlq(self, record, reason):
        self._dlq.append({"record": record, "reason": reason})

    @property
    def dlq(self):
        return list(self._dlq)

    def size(self):
        return sum(len(p) for p in self._data)


class ConsumerGroup:
    """Tracks committed offsets per topic/partition; reports lag."""

    def __init__(self, group_id):
        self.group_id = group_id
        self._committed = defaultdict(int)

    def commit(self, topic, partition, offset):
        self._committed[(topic, partition)] = offset

    def committed(self, topic, partition):
        return self._committed[(topic, partition)]

    def lag(self, topic, partition, end_offset):
        return max(0, end_offset - self.committed(topic, partition))

    def total_lag(self, broker_topics):
        total = 0
        for topic in broker_topics:
            for partition in range(topic.partitions):
                total += self.lag(topic.name, partition, topic.end_offset(partition))
        return total


class Broker:
    """Registry of topics."""

    def __init__(self):
        self._topics = {}

    def topic(self, name, partitions=3):
        if name not in self._topics:
            self._topics[name] = Topic(name, partitions)
        return self._topics[name]

    def topics(self):
        return list(self._topics.values())


def consume_all(topic, group, handler, max_retries=2):
    """Consume every uncommitted record, committing per partition.

    A handler failure retries the record up to max_retries times, then
    the record goes to the DLQ with the failure reason. Returns a dict
    of processed / dlq counts.
    """
    processed = 0
    failed = 0
    for partition in range(topic.partitions):
        offset = group.committed(topic.name, partition)
        for record_offset, record in topic.fetch(partition, offset):
            attempts = 0
            while True:
                try:
                    handler(record["value"])
                    break
                except Exception as exc:  # noqa: BLE001 - retried then DLQ'd
                    attempts += 1
                    if attempts > max_retries:
                        topic.send_to_dlq(record, f"{type(exc).__name__}: {exc}")
                        failed += 1
                        break
            if attempts <= max_retries:
                processed += 1
            group.commit(topic.name, partition, record_offset + 1)
    return {"processed": processed, "dlq": failed}
