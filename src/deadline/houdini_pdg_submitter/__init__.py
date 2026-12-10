# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

"""The workstation half of the Houdini PDG scheduler: the scheduler node, the cook and the submit.

Workers don't get this package. The worker conda package drops every ``deadline/*_submitter``
folder, so only ``deadline.houdini_pdg`` reaches them.
"""
