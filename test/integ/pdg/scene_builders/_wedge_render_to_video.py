# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

"""The network both wedge_render_to_video scenes build: caches, a render, contact sheets, a video.

One Wedge node makes 4 variants of a rock, each with its own roughness and moss amount.
Per variant, a rock cache and then a moss cache are written by ROP Fetch steps on two File
Cache nodes. A Karma render reads both caches, a ROP Composite Output step labels each
frame, an ImageMagick step puts the 4 variants of each frame on one contact sheet, and an
FFmpeg step encodes the contact sheets into one preview video, which it doesn't declare as
an output.

The moss step waits for all of a variant's rock frames, through a Partition by Attribute
node, and so does the render for the moss frames. The render's wire comes from the moss
step only. It reads the rock cache through its USD stage, so the scheduler adds that
dependency itself from the scene's reads.

As built, both caches cook frames 1 to 150 and the render frames 61 to 150, one task per
frame. ``use_first_frame`` cuts the three ROP Fetch steps to frame 1. The rock and the moss
are simple shapes that change with the frame and the variant, so each frame cooks on its own.
"""

from __future__ import annotations

from typing import Tuple

import hou  # type: ignore[import-not-found]
from _build import add_caption_step, add_conda_packages, add_file_cache, add_scheduler
from _build import new_topnet

# The scene's frame range, and the first frame the render cooks.
FRAME_RANGE: Tuple[int, int] = (1, 150)
_FIRST_RENDER_FRAME: int = 61

# How many variants the Wedge node makes.
_VARIANTS: int = 4

# Where each cache writes, per variant and frame.
_CACHE_FILE: str = "$HIP/cache/$OS/variant`@wedgeindex`/$OS.$F4.bgeo.sc"

# The Conda channels and packages the farm needs beyond Houdini: ImageMagick for the sheets.
_CONDA_CHANNELS: str = "deadline-cloud-v2 deadline-cloud conda-forge"
_EXTRA_PACKAGES: Tuple[str, ...] = ("imagemagick",)

# The three ROP Fetch steps, by name.
ROP_FETCH_STEPS: Tuple[str, ...] = ("cache_rock", "cache_moss", "render_rock")


def build() -> hou.Node:
    """The scene over the whole frame range, with the Deadline Cloud Scheduler."""
    hou.playbar.setFrameRange(*FRAME_RANGE)
    hou.playbar.setPlaybackRange(*FRAME_RANGE)
    rock_cache: hou.Node = _build_rock()
    moss_cache: hou.Node = _build_moss(rock_cache)
    render: hou.Node = _build_render(rock_cache, moss_cache)
    topnet: hou.Node = new_topnet()
    scheduler: hou.Node = add_scheduler(topnet)
    scheduler.parm("task_retry_limit").set(1)
    add_conda_packages(scheduler, _CONDA_CHANNELS, _EXTRA_PACKAGES)
    variants: hou.Node = _add_variants(topnet)

    # Per variant: the rock, then the moss once the rock is done, then the render.
    rock_step: hou.Node = _add_fetch(topnet, "cache_rock", variants, rock_cache.path())
    rock_done: hou.Node = _add_wait_for_variant(topnet, "rock_done", rock_step)
    moss_step: hou.Node = _add_fetch(topnet, "cache_moss", rock_done, moss_cache.path())
    moss_done: hou.Node = _add_wait_for_variant(topnet, "moss_done", moss_step)
    render_step: hou.Node = _add_fetch(topnet, "render_rock", moss_done, render.path())
    render_step.parm("useframeoverride").set(1)
    # The range starts as $FSTART, an expression, which a plain set wouldn't replace.
    render_step.parm("range1").deleteAllKeyframes()
    render_step.parm("range1").set(_FIRST_RENDER_FRAME)

    # A label on every frame, one contact sheet per frame, and one video of the sheets.
    label: hou.Node = add_caption_step(
        topnet,
        "label_frames",
        render_step,
        "$HIP/labelled/variant`@wedgeindex`/frame.$F4.png",
        "roughness `@roughness`  moss `@moss_amount`",
    )
    by_frame: hou.Node = topnet.createNode("partitionbyframe", "frame_variants")
    by_frame.setFirstInput(label)
    sheet: hou.Node = topnet.createNode("imagemagick", "contact_sheet")
    sheet.setFirstInput(by_frame)
    sheet.parm("outputfilepath").set("$HIP/sheets/sheet.$F4.png")
    all_sheets: hou.Node = topnet.createNode("waitforall", "all_sheets")
    all_sheets.setFirstInput(sheet)
    video: hou.Node = _add_video(topnet, all_sheets)

    video.setDisplayFlag(True)
    topnet.layoutChildren()
    return topnet


def use_first_frame(topnet: hou.Node) -> None:
    """Cook only frame 1 on the three ROP Fetch steps, so each makes one task per variant."""
    for name in ROP_FETCH_STEPS:
        fetch: hou.Node = topnet.node(name)
        fetch.parm("framegeneration").set(0)
        fetch.parm("useframeoverride").set(1)
        fetch.parm("frameoverride").set(1)


def _build_rock() -> hou.Node:
    """The rock cache: a noisy sphere, rougher with the variant's roughness, that turns with the frame."""
    geo: hou.Node = hou.node("/obj").createNode("geo", "rock")
    sphere: hou.Node = geo.createNode("sphere", "rock_shape")
    sphere.parm("type").set(2)  # polygon
    noise: hou.Node = geo.createNode("mountain::2.0", "rock_noise")
    noise.setFirstInput(sphere)
    noise.parm("height").setExpression('pdgattrib("roughness", 0)', hou.exprLanguage.Hscript)
    turn: hou.Node = geo.createNode("xform", "rock_turn")
    turn.setFirstInput(noise)
    turn.parm("ry").setExpression("$F * 2", hou.exprLanguage.Hscript)
    return add_file_cache(geo, "rock_cache", turn, _CACHE_FILE)


def _build_moss(rock_cache: hou.Node) -> hou.Node:
    """The moss cache: points scattered on the rock, more of them with the variant's moss amount."""
    geo: hou.Node = hou.node("/obj").createNode("geo", "moss")
    rock: hou.Node = geo.createNode("object_merge", "rock_in")
    rock.parm("objpath1").set(rock_cache.path())
    points: hou.Node = geo.createNode("scatter::2.0", "moss_points")
    points.setFirstInput(rock)
    points.parm("npts").setExpression(
        'int(200 + 2000 * pdgattrib("moss_amount", 0))', hou.exprLanguage.Hscript
    )
    points.parm("seed").setExpression("$F", hou.exprLanguage.Hscript)
    return add_file_cache(geo, "moss_cache", points, _CACHE_FILE)


def _build_render(rock_cache: hou.Node, moss_cache: hou.Node) -> hou.Node:
    """The Karma render of both caches through one camera, at 480 x 360."""
    stage: hou.Node = hou.node("/obj").createNode("lopnet", "rock_stage")
    rock: hou.Node = stage.createNode("sopimport", "rock")
    rock.parm("soppath").set(rock_cache.path())
    moss: hou.Node = stage.createNode("sopimport", "moss")
    moss.parm("soppath").set(moss_cache.path())
    both: hou.Node = stage.createNode("merge", "rock_and_moss")
    both.setInput(0, rock)
    both.setInput(1, moss)
    sun: hou.Node = stage.createNode("distantlight::2.0", "sun")
    sun.setFirstInput(both)
    sun.parmTuple("r").set((-40.0, 30.0, 0.0))
    camera: hou.Node = stage.createNode("camera", "shot_camera")
    camera.setFirstInput(sun)
    camera.parmTuple("t").set((0.0, 0.0, 5.0))
    karma: hou.Node = stage.createNode("karma", "render_karma")
    karma.setFirstInput(camera)
    karma.parm("f1").deleteAllKeyframes()
    karma.parm("f1").set(_FIRST_RENDER_FRAME)
    karma.parm("picture").set("$HIP/render/variant`@wedgeindex`/rock.$F4.png")
    karma.parm("camera").set("/cameras/shot_camera")
    karma.parm("resolutionx").set(480)
    karma.parm("resolutiony").set(360)
    # A stand-in scene needs few samples, which keeps each frame to seconds.
    karma.parm("samplesperpixel").set(2)
    return karma


def _add_variants(topnet: hou.Node) -> hou.Node:
    """A Wedge node making the variants, each with a roughness and a moss amount."""
    wedge: hou.Node = topnet.createNode("wedge", "variants")
    wedge.parm("wedgecount").set(_VARIANTS)
    wedge.parm("wedgeattributes").set(2)
    wedge.parm("name1").set("roughness")
    wedge.parmTuple("floatrange1").set((0.1, 0.5))
    wedge.parm("name2").set("moss_amount")
    wedge.parmTuple("floatrange2").set((1.0, 0.2))
    return wedge


def _add_fetch(topnet: hou.Node, name: str, upstream: hou.Node, rop: str) -> hou.Node:
    """A ROP Fetch step that cooks ``rop`` over the scene's frame range, one task per frame."""
    fetch: hou.Node = topnet.createNode("ropfetch", name)
    fetch.setFirstInput(upstream)
    fetch.parm("roppath").set(rop)
    fetch.parm("framegeneration").set(1)
    return fetch


def _add_wait_for_variant(topnet: hou.Node, name: str, upstream: hou.Node) -> hou.Node:
    """A Partition by Attribute node that holds a variant until all its frames are done."""
    partition: hou.Node = topnet.createNode("partitionbyattribute", name)
    partition.setFirstInput(upstream)
    partition.parm("attributes").set(1)
    partition.parm("name1").set("wedgeindex")
    return partition


def _add_video(topnet: hou.Node, upstream: hou.Node) -> hou.Node:
    """The FFmpeg step, with a codec that Houdini's own ffmpeg has.

    Houdini's ffmpeg has no libx264, and the node checks the codec on the workstation
    before the task goes to the farm, so libx264 would fail the last task locally.
    """
    video: hou.Node = topnet.createNode("ffmpegencodevideo", "preview_video")
    video.setFirstInput(upstream)
    video.parm("framelistfile").set("$HIP/preview/frames.txt")
    video.parm("outputfilepath").set("$HIP/preview/preview.mp4")
    video.parm("videocodec").set("libopenh264")
    return video
