# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

# Backwards compatibility: 0.7.15 scenes and installs on workstations could import this old path.

import importlib
import sys

sys.modules[__name__] = importlib.import_module("deadline.houdini_pdg_submitter.houdini.settings")
