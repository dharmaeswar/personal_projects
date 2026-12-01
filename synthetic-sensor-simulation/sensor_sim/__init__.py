"""Synthetic sensor simulation: package exports."""

from .scene import Scene, Box
from .camera import Camera
from .lidar import Lidar
from .radar import Radar
from .weather import Weather
from .evaluation import histogram_gap, detect_and_score

__all__ = ["Scene", "Box", "Camera", "Lidar", "Radar", "Weather",
           "histogram_gap", "detect_and_score"]
