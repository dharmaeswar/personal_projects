#!/usr/bin/env python3
"""Demo entry point: run the spatial UI profiler on a scene file.

Usage:
    python run_demo.py scenes/home-view.json [gaze_x gaze_y gaze_z]

Exit code 0 when the scene is shippable, 1 when layout errors block it.
"""

import sys

from spatial_ui.pipeline import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
