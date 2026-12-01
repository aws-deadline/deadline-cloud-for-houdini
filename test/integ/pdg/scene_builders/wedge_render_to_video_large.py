# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

"""Builds the wedged render-to-video network over its whole frame range: 2,011 tasks in 6 steps.

See ``_wedge_render_to_video.py`` for the network. Runs inside hython.
"""

from __future__ import annotations

from _build import main
from _wedge_render_to_video import build

if __name__ == "__main__":
    main(build)
