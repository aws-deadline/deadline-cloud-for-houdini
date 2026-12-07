# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

"""Builds a scene with one step set to Cache Mode Read Files, beside one that cooks.

Read Files only reads results that already exist and never cooks, so PDG never offers
the step's items to the scheduler. With no results on disk, each item fails on the
workstation. The second step has farm work, so the scheduler starts the cook and
validation runs: a graph whose only step is set to Read Files fails on the workstation
before the scheduler is called. Runs inside hython.
"""

from __future__ import annotations

import hou  # type: ignore[import-not-found]
from _build import add_geometry_writer, add_items, add_scheduler, main, new_topnet, set_menu


def build() -> hou.Node:
    """The scene: items, a geometry step set to Read Files and one that cooks, merged."""
    topnet: hou.Node = new_topnet()
    add_scheduler(topnet)

    items: hou.Node = add_items(topnet, 2)
    read_only: hou.Node = add_geometry_writer(
        topnet, "read_only", items, "$HIP/read_only/item`@pdg_index`.bgeo.sc"
    )
    set_menu(read_only.parm("pdg_cachemode"), "Read Files")
    cooks: hou.Node = add_geometry_writer(
        topnet, "cooks", items, "$HIP/cooks/item`@pdg_index`.bgeo.sc"
    )

    # Cooking the merge cooks both steps.
    both: hou.Node = topnet.createNode("merge", "both")
    both.setInput(0, read_only)
    both.setInput(1, cooks)
    both.setDisplayFlag(True)
    topnet.layoutChildren()
    return topnet


if __name__ == "__main__":
    main(build)
