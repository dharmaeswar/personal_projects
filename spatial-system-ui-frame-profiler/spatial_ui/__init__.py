"""Spatial system UI frame profiler.

Models the system UI of a spatial-computing headset (visionOS-style):
panels floating in 3D space, gaze/pointer hit-testing, layout validation
against ergonomic rules, and frame-time / latency / power / thermal
budgets for a 90 Hz render loop. Pure standard library; all geometry is
deterministic so results reproduce exactly.
"""
