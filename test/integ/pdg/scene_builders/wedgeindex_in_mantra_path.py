# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

"""Builds a lighting wedge whose render path uses a work item attribute as a variable.

A Wedge node makes 12 lighting variants, each with a key light angle and a fill level. A
ROP Geometry Output step writes the prop for each variant, and a ROP Mantra Render step
renders it. The render's image path names the variant as ``$wedgeindex``. That is the
environment variable PDG sets while an item cooks on a worker, and it is empty when the
scheduler evaluates the path on the workstation, so the scheduler refuses the cook as
``attribute_as_variable``. Runs inside hython.
"""

from __future__ import annotations

import hou  # type: ignore[import-not-found]
from _build import add_scheduler, main, new_topnet

_VARIANTS: int = 12


def build() -> hou.Node:
    """The scene, with the Deadline Cloud Scheduler as the network's scheduler."""
    prop: hou.Node = _build_prop()
    camera: hou.Node = _build_lights_and_camera()
    topnet: hou.Node = new_topnet()
    add_scheduler(topnet)

    # Twelve lighting variants.
    variants: hou.Node = topnet.createNode("wedge", "light_variants")
    variants.parm("wedgecount").set(_VARIANTS)
    variants.parm("wedgeattributes").set(2)
    variants.parm("name1").set("key_angle")
    variants.parmTuple("floatrange1").set((-60.0, 60.0))
    variants.parm("name2").set("fill_level")
    variants.parmTuple("floatrange2").set((0.2, 0.6))

    # The prop written once per variant, then rendered.
    props: hou.Node = topnet.createNode("ropgeometry", "write_prop")
    props.setFirstInput(variants)
    props.parm("soppath").set(prop.path())
    props.parm("sopoutput").set("$HIP/props/prop_`@wedgeindex`.bgeo.sc")
    render: hou.Node = topnet.createNode("ropmantra", "render_lighting")
    render.setFirstInput(props)
    render.parm("camera").set(camera.path())
    # $wedgeindex, not `@wedgeindex`: the mistake this scene exists to have refused.
    render.parm("vm_picture").set("$HIP/lighting/variant_$wedgeindex.exr")

    render.setDisplayFlag(True)
    topnet.layoutChildren()
    return topnet


def _build_prop() -> hou.Node:
    """The prop each variant writes: a test shape on a ground plane."""
    geo: hou.Node = hou.node("/obj").createNode("geo", "prop")
    shape: hou.Node = geo.createNode("testgeometry_rubbertoy", "toy")
    ground: hou.Node = geo.createNode("grid", "ground")
    both: hou.Node = geo.createNode("merge", "toy_on_ground")
    both.setInput(0, shape)
    both.setInput(1, ground)
    out: hou.Node = geo.createNode("null", "OUT_prop")
    out.setFirstInput(both)
    out.setDisplayFlag(True)
    return out


def _build_lights_and_camera() -> hou.Node:
    """A key light turned by the variant's angle, a fill light, and the camera. Returns the camera."""
    key: hou.Node = hou.node("/obj").createNode("hlight::2.0", "key_light")
    key.parm("ry").setExpression('pdgattrib("key_angle", 0)', hou.exprLanguage.Hscript)
    fill: hou.Node = hou.node("/obj").createNode("hlight::2.0", "fill_light")
    fill.parm("light_intensity").setExpression(
        'pdgattrib("fill_level", 0)', hou.exprLanguage.Hscript
    )
    camera: hou.Node = hou.node("/obj").createNode("cam", "lighting_camera")
    camera.parmTuple("t").set((0.0, 1.5, 5.0))
    return camera


if __name__ == "__main__":
    main(build)
