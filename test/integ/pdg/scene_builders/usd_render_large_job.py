# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

"""Builds a debris shot: 10 steps and 1,594 tasks over 200 frames, rendered from USD.

A wall cache is written on every half frame, and a debris cache once per frame from it.
From the debris, a mesh and a dust source are cached per frame, the dust source feeds a
dust cache, and an impact map is baked once, on the first frame. A layout of camera and
ground is written to USD in one task. Then a USD ROP writes one stage per frame from frame
5 on, after the preroll, a USD Render step renders each stage, and an FFmpeg step encodes
the frames into one video to check the shot by eye. The steps' task counts differ: 399 half
frames of wall, 200 frames for the caches, one impact map, one layout, 196 frames for the
two USD steps, and one video.

Partition, Wait for All, Work Item Expand and Filter by Range nodes regroup the work items
between the steps. The Wait for All and the Work Item Expand after the debris are bypassed,
as an artist leaves nodes they tried, so work items pass straight through them.

The stage reads the wall cache, which is not wired to the USD ROP, so the scheduler adds
that dependency itself from the scene's reads. It also reads the impact map and the dust
through parms set by Python expressions rather than paths starting with $HIP, which the scheduler
advises about. The display flag sits on the debris mesh, where the artist last looked, so
the test cooks ``shot_video``. Each cache is a simple shape that moves with the frame, so
each frame cooks on its own. Runs inside hython.
"""

from __future__ import annotations

from typing import Optional, Tuple

import hou  # type: ignore[import-not-found]
from _build import add_file_cache, add_scheduler, main, new_topnet

# The shot's frame range, and the first frame rendered after the preroll.
FRAME_RANGE: Tuple[int, int] = (1, 200)
_FIRST_SHOT_FRAME: int = 5


def build() -> hou.Node:
    """The scene, with the Deadline Cloud Scheduler as the network's scheduler."""
    hou.playbar.setFrameRange(*FRAME_RANGE)
    hou.playbar.setPlaybackRange(*FRAME_RANGE)
    wall, debris, mesh, dust_source, dust, impact = _build_caches()
    layout_rop: hou.Node = _build_layout()
    _build_shot_stage(wall, mesh, dust, impact)
    topnet: hou.Node = new_topnet()
    add_scheduler(topnet)

    # The layout, written once, and the wall, written on every half frame.
    layout: hou.Node = _add_fetch(topnet, "layout_usd", None, layout_rop)
    layout.parm("framegeneration").set(0)
    wall_step: hou.Node = _add_fetch(topnet, "wall_sim", None, wall)
    wall_step.parm("framegeneration").set(1)
    wall_step.parmTuple("range").deleteAllKeyframes()
    wall_step.parmTuple("range").set((FRAME_RANGE[0], FRAME_RANGE[1], 0.5))

    # The debris, one task per frame once both of the frame's wall files are written.
    wall_frames: hou.Node = topnet.createNode("partitionbyframe", "wall_frames")
    wall_frames.setFirstInput(wall_step)
    debris_step: hou.Node = _add_fetch(topnet, "debris_sim", wall_frames, debris)
    debris_done: hou.Node = topnet.createNode("waitforall", "debris_done")
    debris_done.setFirstInput(debris_step)
    debris_frames: hou.Node = topnet.createNode("workitemexpand", "debris_frames")
    debris_frames.setFirstInput(debris_done)
    debris_frames.parm("expand").set(1)
    debris_done.bypass(True)
    debris_frames.bypass(True)

    # Per debris frame: a mesh and a dust source, then the dust. The impact map on frame 1 only.
    mesh_step: hou.Node = _add_fetch(topnet, "debris_mesh", debris_frames, mesh)
    source_step: hou.Node = _add_fetch(topnet, "dust_emit", debris_frames, dust_source)
    dust_step: hou.Node = _add_fetch(topnet, "dust_sim", source_step, dust)
    first_frame: hou.Node = topnet.createNode("filterbyrange", "first_frame")
    first_frame.setFirstInput(debris_frames)
    first_frame.parm("rangex").set(FRAME_RANGE[0])
    first_frame.parm("rangey").set(FRAME_RANGE[0])
    impact_step: hou.Node = _add_fetch(topnet, "impact_map", first_frame, impact)

    # Each frame's mesh and dust, joined by the impact map and the layout, after the preroll.
    frame_caches: hou.Node = topnet.createNode("partitionbyindex", "frame_caches")
    frame_caches.setInput(0, mesh_step)
    frame_caches.setInput(1, dust_step)
    shot_inputs: hou.Node = topnet.createNode("partitionbyindex", "shot_inputs")
    for index, upstream in enumerate((frame_caches, impact_step, layout)):
        shot_inputs.setInput(index, upstream)
    # Every frame gets the one impact map and the one layout.
    shot_inputs.parm("secondaryrule").set(0)
    after_preroll: hou.Node = topnet.createNode("filterbyrange", "after_preroll")
    after_preroll.setFirstInput(shot_inputs)
    after_preroll.parm("rangex").set(_FIRST_SHOT_FRAME)
    after_preroll.parm("rangey").set(FRAME_RANGE[1])

    # One stage per frame, then its render.
    stage: hou.Node = topnet.createNode("ropusd", "shot_stage")
    stage.setFirstInput(after_preroll)
    stage.parm("loppath").set("/stage/SHOT")
    stage.parm("lopoutput").set("$HIP/usd/shot/shot.$F4.usd")
    stage.parm("fileperframe").set(1)
    # One self-contained file per frame. Otherwise the debris mesh's layer is saved to a
    # file named after its node, the same on every frame, which the USD ROP refuses.
    stage.parm("savestyle").set("flattenstage")
    render: hou.Node = topnet.createNode("usdrender", "shot_render")
    render.setFirstInput(stage)
    render.parm("useoutputimage").set(1)
    render.parm("outputimage").set("$HIP/render/shot/shot.$F4.exr")
    _add_video(topnet, render)

    mesh_step.setDisplayFlag(True)
    topnet.layoutChildren()
    return topnet


def _build_caches() -> Tuple[hou.Node, hou.Node, hou.Node, hou.Node, hou.Node, hou.Node]:
    """The File Cache nodes the steps write: wall, debris, mesh, dust source, dust, impact map."""
    wall_geo: hou.Node = hou.node("/obj").createNode("geo", "wall")
    wall: hou.Node = add_file_cache(
        wall_geo, "wall_cache", _moving_shape(wall_geo, "box"), "$HIP/cache/wall/wall.$FF.bgeo.sc"
    )

    debris_geo: hou.Node = hou.node("/obj").createNode("geo", "debris")
    pieces: hou.Node = debris_geo.createNode("scatter::2.0", "pieces")
    pieces.setFirstInput(_merge_from(debris_geo, "wall_in", wall))
    pieces.parm("npts").set(300)
    debris: hou.Node = add_file_cache(
        debris_geo, "debris_cache", pieces, "$HIP/cache/debris/debris.$F4.bgeo.sc"
    )
    chunks: hou.Node = debris_geo.createNode("copytopoints::2.0", "chunks")
    chunks.setInput(0, debris_geo.createNode("box", "chunk"))
    chunks.setInput(1, _merge_from(debris_geo, "debris_in", debris))
    chunks.parm("pack").set(0)
    debris_geo.node("chunk").parmTuple("size").set((0.05, 0.05, 0.05))
    mesh: hou.Node = add_file_cache(
        debris_geo, "mesh_cache", chunks, "$HIP/cache/mesh/mesh.$F4.bgeo.sc"
    )

    dust_geo: hou.Node = hou.node("/obj").createNode("geo", "dust")
    emit: hou.Node = dust_geo.createNode("attribwrangle", "emit_density")
    emit.setFirstInput(_merge_from(dust_geo, "debris_in", debris))
    emit.parm("snippet").set("f@density = fit01(rand(@ptnum + @Frame), 0.2, 1.0);")
    dust_source: hou.Node = add_file_cache(
        dust_geo, "dust_source_cache", emit, "$HIP/cache/dust_source/source.$F4.bgeo.sc"
    )
    volume: hou.Node = dust_geo.createNode("volumerasterizeattributes", "dust_volume")
    volume.setFirstInput(_merge_from(dust_geo, "source_in", dust_source))
    volume.parm("attributes").set("density")
    dust: hou.Node = add_file_cache(
        dust_geo, "dust_cache", volume, "$HIP/cache/dust/dust.$F4.bgeo.sc"
    )

    impact_geo: hou.Node = hou.node("/obj").createNode("geo", "impact")
    ground: hou.Node = impact_geo.createNode("grid", "ground")
    impact: hou.Node = add_file_cache(
        impact_geo, "impact_cache", ground, "$HIP/cache/impact/impact_map.bgeo.sc"
    )
    impact.parm("timedependent").set(0)
    return wall, debris, mesh, dust_source, dust, impact


def _build_layout() -> hou.Node:
    """The layout, a camera and a ground plane, and the USD ROP that writes it once."""
    stage: hou.Node = hou.node("/stage")
    camera: hou.Node = stage.createNode("camera", "shot_camera")
    camera.parmTuple("t").set((0.0, 2.0, 12.0))
    ground: hou.Node = stage.createNode("cube", "ground")
    ground.setFirstInput(camera)
    ground.parmTuple("s").set((10.0, 0.1, 10.0))
    rop: hou.Node = stage.createNode("usd_rop", "layout_rop")
    rop.setFirstInput(ground)
    rop.parm("lopoutput").set("$HIP/usd/layout.usda")
    return rop


def _build_shot_stage(wall: hou.Node, mesh: hou.Node, dust: hou.Node, impact: hou.Node) -> hou.Node:
    """The stage the USD ROP writes per frame: the layout, the caches, a light and render settings."""
    stage: hou.Node = hou.node("/stage")
    layout: hou.Node = stage.createNode("sublayer", "layout")
    layout.parm("filepath1").set('`chs("../layout_rop/lopoutput")`')
    walls: hou.Node = _import_sop(stage, "wall_pieces", layout, wall)
    chunks: hou.Node = _import_sop(stage, "debris_chunks", walls, mesh)
    # The dust and the impact map are read through Python expressions, not $HIP paths.
    dust_volume: hou.Node = stage.createNode("sublayer", "dust")
    dust_volume.setFirstInput(chunks)
    dust_volume.parm("filepath1").setExpression(
        f'hou.node("{dust.path()}").evalParm("file")', hou.exprLanguage.Python
    )
    impact_map: hou.Node = stage.createNode("sublayer", "impact_map")
    impact_map.setFirstInput(dust_volume)
    impact_map.parm("filepath1").setExpression(
        f'hou.node("{impact.path()}").evalParm("file")', hou.exprLanguage.Python
    )
    light: hou.Node = stage.createNode("domelight::3.0", "sky")
    light.setFirstInput(impact_map)
    settings: hou.Node = stage.createNode("karmarenderproperties", "render_settings")
    settings.setFirstInput(light)
    settings.parm("camera").set("/cameras/shot_camera")
    settings.parm("picture").set("$HIP/render/shot/shot.$F4.exr")
    # A stand-in stage needs few samples, which keeps each frame to seconds.
    settings.parm("pathtracedsamples").set(2)
    out: hou.Node = stage.createNode("null", "SHOT")
    out.setFirstInput(settings)
    return out


def _import_sop(stage: hou.Node, name: str, upstream: hou.Node, sop: hou.Node) -> hou.Node:
    """A SOP Import node that brings ``sop``'s geometry into the stage."""
    imported: hou.Node = stage.createNode("sopimport", name)
    imported.setFirstInput(upstream)
    imported.parm("soppath").set(sop.path())
    return imported


def _moving_shape(network: hou.Node, shape: str) -> hou.Node:
    """A ``shape`` in ``network`` that rises with the frame."""
    geometry: hou.Node = network.createNode(shape, shape)
    moving: hou.Node = network.createNode("xform", f"{shape}_motion")
    moving.setFirstInput(geometry)
    moving.parm("ty").setExpression("$FF / 20", hou.exprLanguage.Hscript)
    return moving


def _merge_from(network: hou.Node, name: str, cache: hou.Node) -> hou.Node:
    """An Object Merge node in ``network`` that reads ``cache``, so it loads the cache's files."""
    merge: hou.Node = network.createNode("object_merge", name)
    merge.parm("objpath1").set(cache.path())
    return merge


def _add_video(topnet: hou.Node, render: hou.Node) -> hou.Node:
    """A video of every rendered frame, once they are all done.

    The frames are linear EXRs, so ffmpeg converts them to sRGB, or the video would look
    dark. The codec is one that Houdini's own ffmpeg has: the node checks the codec on the
    workstation before the task goes to the farm.
    """
    all_frames: hou.Node = topnet.createNode("waitforall", "all_frames")
    all_frames.setFirstInput(render)
    video: hou.Node = topnet.createNode("ffmpegencodevideo", "shot_video")
    video.setFirstInput(all_frames)
    video.parm("framelistfile").set("$HIP/video/frames.txt")
    video.parm("outputfilepath").set("$HIP/video/shot.mp4")
    video.parm("enableapplytrc").set(1)
    video.parm("applytrc").set("iec61966_2_1")
    video.parm("videocodec").set("libopenh264")
    return video


def _add_fetch(
    topnet: hou.Node, name: str, upstream: Optional[hou.Node], rop: hou.Node
) -> hou.Node:
    """A ROP Fetch step that cooks ``rop`` once per upstream work item."""
    fetch: hou.Node = topnet.createNode("ropfetch", name)
    if upstream is not None:
        fetch.setFirstInput(upstream)
    fetch.parm("roppath").set(rop.path())
    return fetch


if __name__ == "__main__":
    main(build)
