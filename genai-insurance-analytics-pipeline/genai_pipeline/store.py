"""S3-style artifact store (local stand-in) and SQLite helpers.

In production the artifact store maps one-to-one onto boto3 S3 calls
(``put_object`` / ``get_object`` / ``list_objects_v2``) against a
versioned bucket; here it is a local directory addressed with
``s3://<bucket>/<key>`` paths so the pipeline runs offline and the
tests stay deterministic. Nothing here claims a live AWS call happened.
"""

import json
import os
import sqlite3


class ArtifactStore:
    """Versioned local artifact store addressed with s3:// paths."""

    def __init__(self, root, bucket="genai-analytics-artifacts"):
        self.root = root
        self.bucket = bucket
        os.makedirs(os.path.join(root, bucket), exist_ok=True)

    def _path(self, key):
        had_scheme = key.startswith("s3://")
        if had_scheme:
            key = key[len("s3://"):]
        parts = key.split("/", 1)
        if len(parts) == 2 and parts[0] == self.bucket:
            return os.path.join(self.root, self.bucket, parts[1])
        if had_scheme and len(parts) == 2:
            # s3://<other-bucket>/... names the wrong bucket
            raise ValueError(
                f"key must be s3://{self.bucket}/<key>: s3://{key}")
        # bare key, e.g. "reports/x.txt" -> bucket-relative
        return os.path.join(self.root, self.bucket, key)

    def put(self, key, content):
        path = self._path(key)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(content)
        rel = os.path.relpath(path, os.path.join(self.root, self.bucket))
        return f"s3://{self.bucket}/{rel}"

    def put_json(self, key, payload):
        return self.put(key, json.dumps(payload, indent=2, sort_keys=True))

    def get(self, key):
        with open(self._path(key)) as fh:
            return fh.read()

    def list_keys(self, prefix=""):
        base = os.path.join(self.root, self.bucket)
        found = []
        for dirpath, _, files in os.walk(base):
            for name in files:
                rel = os.path.relpath(os.path.join(dirpath, name), base)
                if rel.startswith(prefix):
                    found.append(f"s3://{self.bucket}/{rel}")
        return sorted(found)


def connect(db_path):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn
