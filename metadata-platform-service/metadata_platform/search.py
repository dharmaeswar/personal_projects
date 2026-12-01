"""Discovery: full-text and faceted search over metadata instances.

Customers find content by what its metadata says, not by file name.
Search is token AND over lowercased text (template name, object id, and
every string field value), with optional faceted filters on template,
owner, and a single field value. Results are paginated and sorted by
object id so pages are stable.
"""
from __future__ import annotations


def _tokens(text):
    return [t for t in "".join(c if c.isalnum() else " " for c in text.lower()).split() if t]


class DiscoveryIndex:
    def __init__(self):
        self._entries = []

    def index_instance(self, instance, owner=""):
        # A re-applied template replaces the old entry: search shows the
        # current metadata, never a stale version of the same instance.
        self._entries = [
            e for e in self._entries
            if not (e["object_id"] == instance.object_id
                    and e["template_name"] == instance.template_name)
        ]
        text_parts = [instance.object_id, instance.template_name]
        for value in instance.values.values():
            if isinstance(value, str):
                text_parts.append(value)
            else:
                text_parts.append(str(value))
        self._entries.append(
            {
                "object_id": instance.object_id,
                "template_name": instance.template_name,
                "values": dict(instance.values),
                "owner": owner,
                "tokens": set(_tokens(" ".join(text_parts))),
            }
        )

    def search(self, query="", template=None, owner=None, field=None,
               value=None, limit=10, offset=0):
        wanted = set(_tokens(query)) if query else set()
        matches = []
        for entry in self._entries:
            if template and entry["template_name"] != template:
                continue
            if owner and entry["owner"] != owner:
                continue
            if field is not None:
                if str(entry["values"].get(field, "")) != str(value):
                    continue
            if wanted and not wanted.issubset(entry["tokens"]):
                continue
            matches.append(entry)
        matches.sort(key=lambda e: (e["object_id"], e["template_name"]))
        page = matches[offset:offset + limit]
        return [
            {
                "object_id": e["object_id"],
                "template_name": e["template_name"],
                "values": dict(e["values"]),
                "owner": e["owner"],
            }
            for e in page
        ]

    def count(self):
        return len(self._entries)
