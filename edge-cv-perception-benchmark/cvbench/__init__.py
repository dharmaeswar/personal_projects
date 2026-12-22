"""Edge CV perception benchmark: stereo depth, optical flow, visual odometry,
loop-closure SLAM and an edge-budget profiler — all on seeded synthetic data."""

from . import clinical_visual, flow, geometry, profile, scene, stereo, vo

__all__ = ["clinical_visual", "flow", "geometry", "profile", "scene", "stereo", "vo"]
