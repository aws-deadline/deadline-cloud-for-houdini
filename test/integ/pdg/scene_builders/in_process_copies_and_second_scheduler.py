# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

"""Builds product colour variants that the scheduler refuses for three nodes before it starts.

A Wedge node makes 5 colour variants of a product. A ROP Geometry Output step bakes each
variant, reading the files from an earlier bake when they exist. Each variant is tagged
with a view and rendered from the front and the side with Mantra, 24 frames each. Two File
Copy nodes deliver the frames, a Sort orders them by view, an ImageMagick step puts the
views of each frame side by side, and an FFmpeg step makes one video of them.

The cook is refused when it starts, for three nodes:
- each File Copy node cooks In-Process, the node's default, so it would run in the
  artist's Houdini and not on the farm (``in_process_step``);
- the side render overrides its scheduler with a Local Scheduler (``multiple_schedulers``).

Runs inside hython.
"""

from __future__ import annotations

from typing import Tuple

import hou  # type: ignore[import-not-found]
from _build import add_scheduler, main, new_topnet, set_menu

# The frames each view renders.
_FRAME_RANGE: Tuple[int, int] = (1, 24)
_VARIANTS: int = 5


def build() -> hou.Node:
    """The scene, with the Deadline Cloud Scheduler as the network's scheduler."""
    product: hou.Node = _build_product()
    topnet: hou.Node = new_topnet()
    add_scheduler(topnet)
    local: hou.Node = topnet.createNode("localscheduler", "workstation")

    # Five colour variants, each baked once and read back from disk when already baked.
    variants: hou.Node = topnet.createNode("wedge", "colour_variants")
    variants.parm("wedgecount").set(_VARIANTS)
    variants.parm("wedgeattributes").set(1)
    variants.parm("name1").set("hue")
    variants.parmTuple("floatrange1").set((0.0, 0.8))
    bake: hou.Node = topnet.createNode("ropgeometry", "bake_product")
    bake.setFirstInput(variants)
    bake.parm("soppath").set(product.path())
    bake.parm("sopoutput").set("$HIP/bake/product_`@wedgeindex`.bgeo.sc")
    set_menu(bake.parm("pdg_cachemode"), "Read Files")

    # The front and side views. The side render runs on the workstation's own scheduler:
    # the multiple_schedulers refusal.
    front: hou.Node = _add_view(topnet, bake, "front", (0.0, 1.0, 6.0))
    side: hou.Node = _add_view(topnet, bake, "side", (6.0, 1.0, 0.0))
    side.parm("topscheduler").set(local.path())

    # A File Copy per view, which cooks In-Process by default: the in_process_step refusals.
    deliver_front: hou.Node = _add_delivery(topnet, front, "front")
    deliver_side: hou.Node = _add_delivery(topnet, side, "side")
    views: hou.Node = topnet.createNode("merge", "both_views")
    views.setInput(0, deliver_front)
    views.setInput(1, deliver_side)
    by_view: hou.Node = topnet.createNode("sort", "order_by_view")
    by_view.setFirstInput(views)
    by_view.parm("attributes").set(1)
    by_view.parm("name1").set("view")

    # The views of each frame side by side, then one video.
    per_frame: hou.Node = topnet.createNode("partitionbyframe", "views_per_frame")
    per_frame.setFirstInput(by_view)
    side_by_side: hou.Node = topnet.createNode("imagemagick", "side_by_side")
    side_by_side.setFirstInput(per_frame)
    side_by_side.parm("outputfilepath").set("$HIP/compare/compare.$F4.png")
    every_frame: hou.Node = topnet.createNode("waitforall", "every_frame")
    every_frame.setFirstInput(side_by_side)
    video: hou.Node = topnet.createNode("ffmpegencodevideo", "variants_video")
    video.setFirstInput(every_frame)
    video.parm("framelistfile").set("$HIP/compare/frames.txt")
    video.parm("outputfilepath").set("$HIP/compare/variants.mp4")
    video.parm("videocodec").set("libopenh264")

    video.setDisplayFlag(True)
    topnet.layoutChildren()
    return topnet


def _build_product() -> hou.Node:
    """The product: a torus whose colour follows the variant's hue."""
    geo: hou.Node = hou.node("/obj").createNode("geo", "product")
    shape: hou.Node = geo.createNode("torus", "shape")
    colour: hou.Node = geo.createNode("color", "colourway")
    colour.setFirstInput(shape)
    colour.parm("colortype").set(1)  # HSV
    colour.parm("colorr").setExpression('pdgattrib("hue", 0)', hou.exprLanguage.Hscript)
    out: hou.Node = geo.createNode("null", "OUT_product")
    out.setFirstInput(colour)
    out.setDisplayFlag(True)
    return out


def _add_view(
    topnet: hou.Node, upstream: hou.Node, view: str, position: Tuple[float, float, float]
) -> hou.Node:
    """Tag each variant with ``view``, then a ROP Fetch step rendering it from ``position``."""
    camera: hou.Node = hou.node("/obj").createNode("cam", f"camera_{view}")
    camera.parmTuple("t").set(position)
    camera.setParms({"lookatpath": "/obj/product"})
    rop: hou.Node = hou.node("/out").createNode("ifd", f"mantra_{view}")
    rop.parm("camera").set(camera.path())
    rop.parm("vm_picture").set(f"$HIP/render/{view}/product_`@wedgeindex`.$F4.exr")

    tag: hou.Node = topnet.createNode("attributecreate", f"tag_{view}")
    tag.setFirstInput(upstream)
    tag.parm("stringattribs").set(1)
    tag.parm("stringname1").set("view")
    tag.parm("stringvalue1").set(view)
    render: hou.Node = topnet.createNode("ropfetch", f"render_{view}")
    render.setFirstInput(tag)
    render.parm("roppath").set(rop.path())
    render.parm("framegeneration").set(1)
    render.parmTuple("range").deleteAllKeyframes()
    render.parmTuple("range").set((_FRAME_RANGE[0], _FRAME_RANGE[1], 1))
    return render


def _add_delivery(topnet: hou.Node, render: hou.Node, view: str) -> hou.Node:
    """A File Copy node copying each rendered frame into the delivery folder."""
    copy: hou.Node = topnet.createNode("filecopy", f"deliver_{view}")
    copy.setFirstInput(render)
    copy.parm("filesource").set(0)
    copy.parm("destfile").set(f"$HIP/delivery/{view}/product_`@wedgeindex`.$F4.exr")
    return copy


if __name__ == "__main__":
    main(build)
