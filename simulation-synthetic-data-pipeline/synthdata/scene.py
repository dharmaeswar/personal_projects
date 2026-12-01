"""Scene sampling for synthetic simulation data.

A scene is a seeded, reproducible description of what a simulator would
place in front of a camera: a set of objects (class, centre, size, depth),
a camera pose, and lighting / weather parameters. No game engine or 3D
renderer is used here: the scene is a parameter record, and
``synthdata.render`` turns it into analytic 2D depth and segmentation
arrays. The point of the module is the part a data engineer owns — the
parameter space, the seed discipline, and the coverage of the generated
distribution — not the rendering itself.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

# Object classes the generator can place. Class ids are stable: 0 is always
# background, so masks stay comparable across dataset versions.
CLASSES = ["background", "vehicle", "pedestrian", "cyclist", "barrier", "sign"]
CLASS_IDS = {name: i for i, name in enumerate(CLASSES)}

WEATHERS = ["clear", "overcast", "rain", "fog"]
LIGHTINGS = ["day", "dusk", "night"]


@dataclass
class SceneConfig:
    """Parameters of one generated scene family."""

    width: int = 64
    height: int = 48
    min_objects: int = 1
    max_objects: int = 6
    min_size: int = 3
    max_size: int = 12
    min_depth_m: float = 2.0
    max_depth_m: float = 60.0
    weather: str | None = None  # None = sampled per scene
    lighting: str | None = None

    def validate(self) -> None:
        if self.width <= 0 or self.height <= 0:
            raise ValueError("image width and height must be positive")
        if not 0 <= self.min_objects <= self.max_objects:
            raise ValueError("object counts must satisfy 0 <= min <= max")
        if not 0 < self.min_size <= self.max_size:
            raise ValueError("object sizes must satisfy 0 < min <= max")
        if self.min_size >= min(self.width, self.height):
            raise ValueError("min_size must fit inside the frame")
        if not 0 < self.min_depth_m <= self.max_depth_m:
            raise ValueError("depths must satisfy 0 < min <= max")
        if self.weather is not None and self.weather not in WEATHERS:
            raise ValueError(f"unknown weather: {self.weather!r}")
        if self.lighting is not None and self.lighting not in LIGHTINGS:
            raise ValueError(f"unknown lighting: {self.lighting!r}")


@dataclass
class SceneObject:
    class_id: int
    class_name: str
    cx: float  # centre x in pixels
    cy: float  # centre y in pixels
    size: int  # half-side in pixels (objects are squares in the analytic render)
    depth_m: float


@dataclass
class Scene:
    index: int
    seed: int
    config: SceneConfig
    objects: list = field(default_factory=list)
    weather: str = "clear"
    lighting: str = "day"
    camera_pitch_deg: float = 0.0

    def to_dict(self) -> dict:
        return {
            "index": self.index,
            "seed": self.seed,
            "weather": self.weather,
            "lighting": self.lighting,
            "camera_pitch_deg": self.camera_pitch_deg,
            "objects": [
                {
                    "class_id": o.class_id,
                    "class_name": o.class_name,
                    "cx": o.cx,
                    "cy": o.cy,
                    "size": o.size,
                    "depth_m": o.depth_m,
                }
                for o in self.objects
            ],
        }


class SceneSampler:
    """Seeded sampler: the same seed always yields the same scenes."""

    def __init__(self, config: SceneConfig, seed: int):
        config.validate()
        self.config = config
        self.seed = seed

    def sample(self, index: int) -> Scene:
        rng = random.Random(f"{self.seed}:{index}")
        cfg = self.config
        n = rng.randint(cfg.min_objects, cfg.max_objects)
        objects = []
        for _ in range(n):
            name = rng.choice(CLASSES[1:])
            size = rng.randint(cfg.min_size, cfg.max_size)
            cx = rng.uniform(size, cfg.width - size)
            cy = rng.uniform(size, cfg.height - size)
            depth = round(rng.uniform(cfg.min_depth_m, cfg.max_depth_m), 2)
            objects.append(
                SceneObject(
                    class_id=CLASS_IDS[name],
                    class_name=name,
                    cx=cx,
                    cy=cy,
                    size=size,
                    depth_m=depth,
                )
            )
        # Nearer objects occlude farther ones, so sort far-to-near for the renderer.
        objects.sort(key=lambda o: o.depth_m, reverse=True)
        return Scene(
            index=index,
            seed=self.seed,
            config=cfg,
            objects=objects,
            weather=cfg.weather or rng.choice(WEATHERS),
            lighting=cfg.lighting or rng.choice(LIGHTINGS),
            camera_pitch_deg=round(rng.uniform(-5.0, 5.0), 2),
        )

    def sample_many(self, n_scenes: int) -> list:
        if n_scenes < 0:
            raise ValueError("n_scenes must be >= 0")
        return [self.sample(i) for i in range(n_scenes)]
