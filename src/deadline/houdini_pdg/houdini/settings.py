# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

"""Moved to ``deadline.houdini_pdg_submitter.houdini.settings``.

Saved scenes, embedded scheduler HDAs and installed package files from 0.7.15 on import
the old path, so it stays importable. The old name is the new module, not a copy.
"""

import importlib
import sys

sys.modules[__name__] = importlib.import_module("deadline.houdini_pdg_submitter.houdini.settings")
