"""Metadata catalog: validated metadata instances attached to objects.

Each instance is one template applied to one object (a file, folder, or
dataset). Instances are versioned: re-applying a template creates a new
instance version and keeps the history, so an audit can show what the
metadata said at any point. Applying to a deprecated template version is
refused, and values that fail template validation are never stored.
"""
from __future__ import annotations

from dataclasses import dataclass, field as dc_field


@dataclass
class MetadataInstance:
    object_id: str
    template_name: str
    template_version: int
    values: dict
    version: int
    seq: int


class MetadataCatalog:
    def __init__(self, registry):
        self.registry = registry
        self._instances = {}
        self._seq = 0

    def apply(self, object_id, template_name, values, template_version=None):
        template = self.registry.get(template_name, template_version)
        if template.deprecated:
            raise ValueError(
                f"template {template_name!r} version {template.version} "
                "is deprecated; apply against the latest version"
            )
        errors = template.validate(values)
        if errors:
            raise ValueError("; ".join(errors))
        self._seq += 1
        key = (object_id, template_name)
        history = self._instances.setdefault(key, [])
        instance = MetadataInstance(
            object_id=object_id,
            template_name=template_name,
            template_version=template.version,
            values=dict(values),
            version=len(history) + 1,
            seq=self._seq,
        )
        history.append(instance)
        return instance

    def get(self, object_id, template_name):
        history = self._instances.get((object_id, template_name))
        return history[-1] if history else None

    def history(self, object_id, template_name):
        return list(self._instances.get((object_id, template_name), []))

    def remove(self, object_id, template_name):
        return self._instances.pop((object_id, template_name), None) is not None

    def objects_with_template(self, template_name):
        return sorted(
            object_id
            for (object_id, name) in self._instances
            if name == template_name
        )

    def all_instances(self):
        return [h[-1] for h in self._instances.values()]
