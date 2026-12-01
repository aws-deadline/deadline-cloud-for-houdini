# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

"""Builds the wedged render-to-video network on frame 1 only: 18 tasks in 6 steps.

The same network as ``wedge_render_to_video_large``, with its three ROP Fetch steps cut to
frame 1, so each makes one task per variant. See ``_wedge_render_to_video.py`` for the
network. Runs inside hython.
"""

from __future__ import annotations

import hou  # type: ignore[import-not-found]
from _build import main
from _wedge_render_to_video import build as build_wedge_render_to_video
from _wedge_render_to_video import use_first_frame


def build() -> hou.Node:
    """The network with its ROP Fetch steps on frame 1."""
    topnet: hou.Node = build_wedge_render_to_video()
    use_first_frame(topnet)
    return topnet


if __name__ == "__main__":
    main(build)
