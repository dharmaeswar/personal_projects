"""Desktop sync client: virtual file system, change journal, offline queue.

Models the client side of a cloud-drive desktop application (Box Drive
shape): files appear in the local file system as placeholders and their
content is fetched (hydrated) on demand; local edits are journaled and
uploaded in checksummed chunks; remote changes are downloaded; a file
changed on both sides becomes a conflict instead of silently overwriting
one side; and while the network is down, work queues up and flushes with
recorded exponential backoff when connectivity returns.

Honest scope: a Python model of the sync *semantics* (placeholders,
journaling, chunked checksummed transfer, conflict handling, offline
queue, IPC-style event bus). It is NOT a real virtual file system driver,
NOT a Windows shell extension or macOS File Provider, and it performs no
real network or file-system calls: all trees, content, and the "remote"
are in-memory and seeded. C++, C#, Swift, Win32/COM, and real OS
integration are gaps on the author's record and are not claimed here.
"""

import hashlib
import json


def _canonical(payload):
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")


def chunk_checksums(data, chunk_size=4096):
    """SHA-256 per chunk, so a failed chunk can be retried without resending all."""
    if not isinstance(data, (bytes, bytearray)):
        data = _canonical(data)
    return [
        hashlib.sha256(bytes(data[i:i + chunk_size])).hexdigest()
        for i in range(0, max(len(data), 1), chunk_size)
    ]


def content_hash(data):
    if not isinstance(data, (bytes, bytearray)):
        data = _canonical(data)
    return hashlib.sha256(bytes(data)).hexdigest()


class SyncError(ValueError):
    """Raised for invalid sync operations (unknown path, bad hash, bad op)."""


class TransientRemoteError(RuntimeError):
    """Simulated transient remote failure; the client retries these."""


class FileEntry:
    """One file in the virtual tree: metadata always present, content on demand."""

    def __init__(self, path, size, content_hash, version=1):
        self.path = path
        self.size = size
        self.content_hash = content_hash
        self.version = version
        self.hydrated = False
        self.content = None

    def to_dict(self):
        return {
            "path": self.path,
            "size": self.size,
            "content_hash": self.content_hash,
            "version": self.version,
            "hydrated": self.hydrated,
        }


class VirtualFileTree:
    """Placeholder tree: millions of entries are cheap; content is fetched lazily."""

    def __init__(self):
        self.entries = {}

    def add_placeholder(self, path, size, content_hash):
        if path in self.entries:
            raise SyncError(f"placeholder already exists: {path!r}")
        self.entries[path] = FileEntry(path, size, content_hash)
        return self.entries[path]

    def get(self, path):
        entry = self.entries.get(path)
        if entry is None:
            raise SyncError(f"no such file in virtual tree: {path!r}")
        return entry

    def hydrate(self, path, data):
        """Fetch content on demand; the hash must match the placeholder or it is rejected."""
        entry = self.get(path)
        if content_hash(data) != entry.content_hash:
            raise SyncError(f"hydrated content hash mismatch for {path!r}")
        entry.content = bytes(data)
        entry.hydrated = True
        return entry

    def evict(self, path):
        """Drop local content back to a placeholder to reclaim disk."""
        entry = self.get(path)
        entry.content = None
        entry.hydrated = False
        return entry

    def remove(self, path):
        if path not in self.entries:
            raise SyncError(f"no such file in virtual tree: {path!r}")
        del self.entries[path]

    def count(self):
        return len(self.entries)

    def hydrated_count(self):
        return sum(1 for e in self.entries.values() if e.hydrated)

    def total_size(self):
        return sum(e.size for e in self.entries.values())


class ChangeJournal:
    """Ordered log of local changes; the source of truth for what to upload."""

    OPS = ("create", "update", "delete", "rename")

    def __init__(self):
        self.entries = []
        self._seq = 0

    @property
    def last_seq(self):
        return self._seq

    def record(self, op, path, new_path=None):
        if op not in self.OPS:
            raise SyncError(f"unknown journal op: {op!r}")
        self._seq += 1
        entry = {"seq": self._seq, "op": op, "path": path}
        if new_path is not None:
            entry["new_path"] = new_path
        self.entries.append(entry)
        return entry

    def since(self, seq):
        return [e for e in self.entries if e["seq"] > seq]


class LocalEventBus:
    """Typed in-process message queue standing in for the IPC channel
    between the desktop UI process and the sync-engine process."""

    def __init__(self):
        self._queue = []

    def send(self, sender, kind, payload):
        if kind not in ("file-changed", "sync-started", "sync-finished",
                        "conflict", "offline", "online", "error"):
            raise SyncError(f"unknown bus message kind: {kind!r}")
        self._queue.append({"sender": sender, "kind": kind, "payload": payload})

    def receive(self):
        return self._queue.pop(0) if self._queue else None

    def drain(self):
        messages, self._queue = self._queue, []
        return messages

    def pending(self):
        return len(self._queue)


class SyncClient:
    """Sync engine: journal -> checksummed chunked upload, remote download,
    conflict handling, offline queue with recorded backoff."""

    BACKOFF_SECONDS = (1, 2, 4, 8, 16)

    def __init__(self, tree, remote=None, bus=None):
        self.tree = tree
        self.remote = remote if remote is not None else {}
        self.bus = bus if bus is not None else LocalEventBus()
        self.journal = ChangeJournal()
        self.online = True
        self.last_synced_seq = 0
        self.retry_delays = []
        self.fail_next_uploads = 0  # test hook: simulate transient remote failures
        # path -> remote version the client last synced (for conflict detection)
        self._base_versions = {}

    def apply_local_change(self, op, path, data=None, new_path=None):
        """Record a local change and update the placeholder tree."""
        if op in ("create", "update"):
            if data is None:
                raise SyncError(f"{op} needs content for {path!r}")
            data = bytes(data)
            if path in self.tree.entries:
                entry = self.tree.get(path)
                entry.size = len(data)
                entry.content_hash = content_hash(data)
                entry.content = data
                entry.hydrated = True
            else:
                entry = self.tree.add_placeholder(path, len(data), content_hash(data))
                entry.content = data
                entry.hydrated = True
        elif op == "delete":
            if path in self.tree.entries:
                self.tree.remove(path)
        elif op == "rename":
            if new_path is None:
                raise SyncError("rename needs new_path")
            entry = self.tree.get(path)
            self.tree.remove(path)
            self.tree.add_placeholder(new_path, entry.size, entry.content_hash)
            moved = self.tree.get(new_path)
            moved.content = entry.content
            moved.hydrated = entry.hydrated
            moved.version = entry.version
        else:
            raise SyncError(f"unknown local change op: {op!r}")
        self.journal.record(op, path, new_path=new_path)
        self.bus.send("ui", "file-changed", {"op": op, "path": path})
        return self.journal.last_seq

    def _upload(self, path):
        if self.fail_next_uploads > 0:
            self.fail_next_uploads -= 1
            raise TransientRemoteError(f"remote rejected upload of {path!r}")
        entry = self.tree.get(path)
        checksums = chunk_checksums(entry.content or b"")
        new_version = self.remote.get(path, {}).get("version", 0) + 1
        self.remote[path] = {
            "content_hash": entry.content_hash,
            "size": entry.size,
            "version": new_version,
            "chunks": checksums,
        }
        entry.version = new_version
        self._base_versions[path] = new_version
        return len(checksums)

    def _download(self, path):
        remote = self.remote[path]
        if path in self.tree.entries:
            entry = self.tree.get(path)
            entry.size = remote["size"]
            entry.content_hash = remote["content_hash"]
            entry.version = remote["version"]
        else:
            entry = self.tree.add_placeholder(path, remote["size"], remote["content_hash"])
            entry.version = remote["version"]
        entry.hydrated = False
        entry.content = None
        self._base_versions[path] = remote["version"]
        return entry

    def _conflict_path(self, path):
        base, _, ext = path.rpartition(".")
        stem = base if base else path
        suffix = f".{ext}" if base else ""
        n = 1
        while True:
            candidate = f"{stem} (conflict {n}){suffix}"
            if candidate not in self.tree.entries and candidate not in self.remote:
                return candidate
            n += 1

    def sync(self):
        """One sync pass. Returns a report dict; never raises on conflicts
        or transient failures — those are recorded in the report."""
        report = {"uploaded": 0, "downloaded": 0, "conflicts": [],
                  "deleted_remote": 0, "retries": 0, "queued": 0, "errors": []}
        if not self.online:
            report["queued"] = len(self.journal.since(self.last_synced_seq))
            self.bus.send("engine", "offline", {"queued": report["queued"]})
            return report
        self.bus.send("engine", "sync-started", {"from_seq": self.last_synced_seq})
        pending = self.journal.since(self.last_synced_seq)
        for entry in pending:
            path, op = entry["path"], entry["op"]
            if op == "delete":
                if path in self.remote:
                    del self.remote[path]
                    report["deleted_remote"] += 1
                self._base_versions.pop(path, None)
                continue
            if op == "rename":
                new_path = entry["new_path"]
                if path in self.remote:
                    self.remote[new_path] = self.remote.pop(path)
                if path in self._base_versions:
                    self._base_versions[new_path] = self._base_versions.pop(path)
                path = new_path
            # Conflict: remote moved past the version we last synced AND we changed it locally.
            remote = self.remote.get(path)
            if (remote is not None
                    and remote["version"] != self._base_versions.get(path, 0)
                    and op in ("create", "update")):
                kept = self._conflict_path(path)
                local = self.tree.get(path)
                self.tree.add_placeholder(kept, local.size, local.content_hash)
                kept_entry = self.tree.get(kept)
                kept_entry.content = local.content
                kept_entry.hydrated = local.hydrated
                kept_entry.version = local.version
                report["conflicts"].append({"path": path, "kept_as": kept})
                self.bus.send("engine", "conflict", {"path": path, "kept_as": kept})
                self._download(path)
                report["downloaded"] += 1
                continue
            attempt = 0
            while True:
                try:
                    report["uploaded"] += self._upload(path)
                    break
                except TransientRemoteError as exc:
                    delay = self.BACKOFF_SECONDS[min(attempt, len(self.BACKOFF_SECONDS) - 1)]
                    self.retry_delays.append(delay)
                    report["retries"] += 1
                    attempt += 1
                    if attempt > len(self.BACKOFF_SECONDS):
                        report["errors"].append(str(exc))
                        break
        # Download remote changes we have not seen (new files, remote-only edits).
        for path in sorted(self.remote):
            remote = self.remote[path]
            if path not in self.tree.entries:
                self._download(path)
                report["downloaded"] += 1
            elif (remote["version"] != self._base_versions.get(path, 0)
                    and remote["content_hash"] != self.tree.get(path).content_hash
                    and not any(e["path"] == path for e in pending)):
                self._download(path)
                report["downloaded"] += 1
        self.last_synced_seq = self.journal.last_seq
        self.bus.send("engine", "sync-finished", report)
        return report

    def set_online(self, online):
        self.online = online
        self.bus.send("engine", "online" if online else "offline", {})


def seed_sync_client(num_files=200):
    """Deterministic seeded client: a virtual tree of placeholder files and
    a matching remote, as if the first sync already happened."""
    tree = VirtualFileTree()
    remote = {}
    for i in range(num_files):
        path = f"Documents/report-{i:04d}.txt"
        data = f"seeded report {i}\n".encode()
        entry = tree.add_placeholder(path, len(data), content_hash(data))
        entry.version = 1
        remote[path] = {"content_hash": entry.content_hash, "size": len(data),
                        "version": 1, "chunks": chunk_checksums(data)}
    client = SyncClient(tree, remote)
    client._base_versions = {p: 1 for p in remote}
    return client


def run_sync_demo(num_files=200):
    """End-to-end desktop sync demo: local edit, remote edit, conflict, offline queue."""
    client = seed_sync_client(num_files)
    edited = "Documents/report-0007.txt"
    client.apply_local_change("update", edited, b"local edit of report 7\n")
    # A teammate edits the same file on the server while we are offline.
    client.remote[edited] = {
        "content_hash": content_hash(b"teammate edit of report 7\n"),
        "size": 27, "version": 2,
        "chunks": chunk_checksums(b"teammate edit of report 7\n"),
    }
    client.set_online(False)
    client.apply_local_change("create", "Documents/new-note.txt", b"written offline\n")
    offline_report = client.sync()
    client.set_online(True)
    report = client.sync()
    return {
        "files_in_tree": client.tree.count(),
        "hydrated": client.tree.hydrated_count(),
        "offline_queued": offline_report["queued"],
        "uploaded_chunks": report["uploaded"],
        "downloaded": report["downloaded"],
        "conflicts": report["conflicts"],
        "retries": report["retries"],
        "retry_delays": client.retry_delays,
    }
