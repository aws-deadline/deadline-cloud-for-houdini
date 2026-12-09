# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""Independent bundle, local-render, and mock-service checks for both GUI backends."""

import json
import subprocess
import time

import yaml
from deadline_test_fixtures.job_bundle import find_complete_job_bundle

from test.integ.helpers.image_comparison import assert_all_images_close


def verify_export_and_render(gui_session, custom):
    _, export, backend, work, env = gui_session
    deadline = time.monotonic() + 60
    bundle = None
    while time.monotonic() < deadline:
        bundle = find_complete_job_bundle(export)
        if bundle is not None:
            break
        time.sleep(0.5)
    assert bundle is not None, f"No complete exported bundle under {export}"
    for name in ("template.yaml", "parameter_values.yaml", "asset_references.yaml"):
        assert (bundle / name).is_file(), name
    parameters = {
        item["name"]: item["value"]
        for item in yaml.safe_load((bundle / "parameter_values.yaml").read_text())[
            "parameterValues"
        ]
    }
    assert parameters["deadline:priority"] == (51 if custom else 50)
    assert parameters["deadline:maxFailedTasksCount"] == (7 if custom else 20)
    assert parameters["deadline:maxRetriesPerTask"] == (2 if custom else 5)
    assert parameters["HipFile"].replace("\\", "/") == (work / "scene/test.hip").as_posix()
    template = yaml.safe_load((bundle / "template.yaml").read_text())
    assert template["name"] == ("GUI edited scene" if custom else "test")
    assets = yaml.safe_load((bundle / "asset_references.yaml").read_text())["assetReferences"]
    assert parameters["HipFile"] in assets["inputs"]["filenames"]
    counts = dict(backend.call_counts)
    (work / "mock-traffic.json").write_text(json.dumps(counts, indent=2), encoding="utf-8")
    assert backend.unmatched_requests == [], backend.unmatched_requests
    assert counts.get("ListFarms", 0) >= 1, counts
    assert counts.get("ListQueueEnvironments", 0) >= 1, counts
    assert any(counts.get(operation, 0) for operation in ("ListQueues", "GetQueue")), counts
    assert counts.get("CreateJob", 0) == 0, counts
    # Render precisely the exported GUI bundle, using its values and every step.
    # This is local OpenJD execution; it does not create a Deadline job.
    job_parameters = {
        key: value for key, value in parameters.items() if not key.startswith("deadline:")
    }
    for index, step in enumerate(template["steps"]):
        result = subprocess.run(
            [
                "openjd",
                "run",
                str(bundle / "template.yaml"),
                "--step",
                step["name"],
                "--job-param",
                json.dumps(job_parameters),
            ],
            env=env,
            capture_output=True,
            text=True,
            timeout=600,
        )
        (work / f"local-render-{index}.log").write_text(
            result.stdout + result.stderr, encoding="utf-8"
        )
        assert result.returncode == 0, result.stdout + result.stderr
    from pathlib import Path

    repo = Path(__file__).resolve().parents[2]
    assert_all_images_close(
        repo / "test/integ/test_scripts/minimal_test/expected_images", work / "scene/render"
    )


def verify_submission(gui_session, custom=False):
    _, _, backend, work, _ = gui_session
    snapshot = backend.snapshot()
    (work / "mock-submission.json").write_text(json.dumps(snapshot, indent=2), encoding="utf-8")
    assert snapshot["unmatched_requests"] == [], snapshot
    assert snapshot["call_counts"]["CreateJob"] == 1, snapshot
    assert snapshot["call_counts"]["GetJob"] >= 1, snapshot
    jobs = snapshot["resources"]["jobs"]
    assert len(jobs) == 1, jobs
    job = jobs[0]
    assert job["farmId"] == backend.farm_id
    assert job["queueId"] == backend.queue_id
    assert job["lifecycleStatus"] == "CREATE_COMPLETE"
    assert job["priority"] == (51 if custom else 50)
    assert job["maxFailedTasksCount"] == (7 if custom else 20)
    assert job["maxRetriesPerTask"] == (2 if custom else 5)
    assert not job.get("attachments"), job
    assert job["templateType"] == "YAML"
    template = yaml.safe_load(job["template"])
    assert template["name"] == ("GUI mock submission" if custom else "test")
    assert template["steps"], template
    hip_file = job["parameters"]["HipFile"]["path"]
    assert hip_file.replace("\\", "/") == (work / "scene/test.hip").as_posix()
    # The mock validates both the OpenJD template and the submitted parameter
    # values before returning CREATE_COMPLETE. Also compare with the actual
    # history bundle produced by the GUI, including its asset references.
    bundles = list((work / "history").rglob("template.yaml"))
    assert bundles, f"No submission history bundle under {work}"
    assert any(yaml.safe_load(path.read_text()) == template for path in bundles)
    assets = list((work / "history").rglob("asset_references.yaml"))
    assert assets
    assert any(
        hip_file in yaml.safe_load(path.read_text())["assetReferences"]["inputs"]["filenames"]
        for path in assets
    )
    return job
