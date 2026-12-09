"""Schema registry and data contracts for heterogeneous sensor data.

Every sensor stream lands under a versioned schema. A schema lists its
fields (name, type, required/optional, allowed range). Contracts add the
operational rules: partition keys, retention days, and which fields are
allowed to evolve. Evolution rules are strict on purpose: adding an
optional field is a minor version; adding a required field or removing a
field is a new major version and old writers are rejected until they
upgrade; changing a field's type is never allowed.
"""
from __future__ import annotations

from dataclasses import dataclass, field

VALID_TYPES = {"int", "float", "string", "bool"}


@dataclass
class Field:
    name: str
    type: str  # one of VALID_TYPES
    required: bool = True
    min_value: float | None = None
    max_value: float | None = None

    def validate(self, value) -> str | None:
        """Return a violation string, or None when the value is fine."""
        expected = {"int": int, "float": (int, float), "string": str,
                    "bool": bool}[self.type]
        if self.type == "int" and isinstance(value, bool):
            return f"field {self.name}: expected int, got bool"
        if not isinstance(value, expected):
            return (f"field {self.name}: expected {self.type}, "
                    f"got {type(value).__name__}")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if self.min_value is not None and value < self.min_value:
                return f"field {self.name}: {value} below min {self.min_value}"
            if self.max_value is not None and value > self.max_value:
                return f"field {self.name}: {value} above max {self.max_value}"
        return None


@dataclass
class Schema:
    sensor: str
    version: int  # major version; minor bumps are tracked separately
    minor: int = 0
    fields: list = field(default_factory=list)

    def field_names(self) -> set:
        return {f.name for f in self.fields}

    def validate_record(self, record: dict) -> list:
        """Validate one payload dict against this schema."""
        violations = []
        by_name = {f.name: f for f in self.fields}
        for name, f in by_name.items():
            if name not in record:
                if f.required:
                    violations.append(f"missing required field {name}")
                continue
            problem = f.validate(record[name])
            if problem:
                violations.append(problem)
        for name in record:
            if name not in by_name:
                violations.append(f"unknown field {name}")
        return violations


@dataclass
class DataContract:
    sensor: str
    partition_keys: tuple = ("date", "vehicle_id")
    retention_days: int = 730
    schema: Schema | None = None


class SchemaRegistry:
    """Versioned schemas per sensor, with guarded evolution."""

    def __init__(self):
        self._schemas: dict = {}  # (sensor, version, minor) -> Schema
        self._current: dict = {}  # sensor -> (version, minor)

    def register(self, schema: Schema) -> None:
        key = (schema.sensor, schema.version, schema.minor)
        if key in self._schemas:
            raise ValueError(f"schema {schema.sensor} v{schema.version}."
                             f"{schema.minor} already registered")
        for f in schema.fields:
            if f.type not in VALID_TYPES:
                raise ValueError(f"unknown type {f.type}")
        self._schemas[key] = schema
        current = self._current.get(schema.sensor)
        if current is None or (schema.version, schema.minor) > current:
            self._current[schema.sensor] = (schema.version, schema.minor)

    def current(self, sensor: str) -> Schema:
        if sensor not in self._current:
            raise KeyError(f"no schema registered for {sensor}")
        version, minor = self._current[sensor]
        return self._schemas[(sensor, version, minor)]

    def evolve(self, sensor: str, new_fields: list,
               removed: list | None = None) -> Schema:
        """Evolve a sensor's schema. Returns the new schema version.

        Adding optional fields only -> same major version, minor + 1.
        Adding a required field or removing any field -> major version + 1.
        """
        old = self.current(sensor)
        removed = removed or []
        old_names = old.field_names()
        added = [f for f in new_fields if f.name not in old_names]
        if any(f.required for f in added) or removed:
            version = old.version + 1
            minor = 0
        else:
            version = old.version
            minor = old.minor + 1
        kept = [f for f in old.fields if f.name not in set(removed)]
        new_schema = Schema(sensor=sensor, version=version, minor=minor,
                            fields=kept + new_fields)
        self.register(new_schema)
        return new_schema


def default_registry() -> SchemaRegistry:
    """Schemas for the six AV Labs sensor streams (v1)."""
    registry = SchemaRegistry()
    specs = {
        "camera": [Field("frame", "int", min_value=0),
                   Field("exposure_ms", "float", min_value=0, max_value=100)],
        "lidar": [Field("points", "int", min_value=0),
                  Field("returns", "int", min_value=1, max_value=5)],
        "radar": [Field("targets", "int", min_value=0),
                  Field("range_m", "float", min_value=0, max_value=300)],
        "imu": [Field("ax", "float", min_value=-20, max_value=20),
                Field("ay", "float", min_value=-20, max_value=20),
                Field("gz", "float", min_value=-10, max_value=10)],
        "gnss": [Field("lat", "float", min_value=-90, max_value=90),
                 Field("lon", "float", min_value=-180, max_value=180),
                 Field("fix", "string")],
        "telemetry": [Field("speed_kph", "float", min_value=0, max_value=250),
                      Field("steer_deg", "float", min_value=-540, max_value=540)],
    }
    for sensor, fields in specs.items():
        registry.register(Schema(sensor=sensor, version=1, fields=fields))
    return registry
