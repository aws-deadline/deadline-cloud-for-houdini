# Houdini release automation

Release PR review/merge and review of the generated Conda recipe CR remain human
steps. Starting a weekly bump, checking Conda propagation, and publishing a ready
release do not require a separate approval.

## Weekly preparation

`Release: Bump` runs Mondays at 14:00 UTC. It uses the repository's semantic-release
configuration and exits successfully without creating artifacts when no version
bump is needed. Scheduled bumps wait while the latest version tag has no completed
GitHub Release, so a slow Conda promotion cannot be overtaken by another release.
Manual dispatch retains `auto`, `patch`, `minor`, and `major` for recovery.

Merging the generated changelog PR starts `Release: Prepare`:

1. Validate/create the release tag and resolve it to a commit reachable from mainline.
2. Run unit tests and the existing Linux/Windows/macOS CodeBuild integration matrix
   against that tag.
3. Run the Windows GUI baseline, then Linux, against the resolved release commit.
   These calls use the reviewed workflow revision's harness and record both source
   and harness commits. The GUI calls are serialized because they share licenses.
4. Only after all tests succeed, build/stage all three installers and publish the
   tagged Python package to CodeArtifact, starting the Conda adaptor update process.

GUI coverage remains the current Houdini 22.0.368 ROP suite. This change does not
add macOS GUI coverage or expand the supported-version test matrix.

## Scheduled publication

`Release: Publish` checks every six hours, at minute 17. The shared readiness
action checks the exact `houdini-openjd` release version for `linux-64` in the
public Deadline Cloud Conda manifest. This platform list describes the Conda
adaptor package; installers are still published for Linux, Windows, and macOS.

A missing package/platform remains pending and publishes nothing. Invalid manifest
responses fail visibly. The initial wait limit is 28 days to accommodate the
separately reviewed Conda recipe CR and promotion; adjust it after measuring actual
Houdini release latency. An overdue release fails and holds later scheduled bumps
until recovered. No runner stays allocated between readiness checks.

Once Conda is ready, publication requires a successful canonical mainline
`Release: Prepare` run for that tag (including manually dispatched recovery runs).
This prevents publication from racing the test/build jobs, including when a Conda
version already exists. The workflow validates the tag again, rebuilds the release
artifacts, publishes the staged installers and PyPI package, and creates the GitHub
Release last. All public outputs use the same tag. Existing PyPI files are skipped
on retry; the completed GitHub Release makes later readiness checks a no-op.

Bump/Prepare use concurrency group `release`; Publish uses `release-public` so a
scheduled readiness check cannot replace a pending preparation run. All release
entry points require the canonical repository and mainline branch.

## Consistency with other DCCs

The workflow split, weekly schedule, Python setup action pin, shared release
workflows, and shared readiness action follow the existing
[Nuke](https://github.com/aws-deadline/deadline-cloud-for-nuke/tree/mainline/.github/workflows),
[Maya](https://github.com/aws-deadline/deadline-cloud-for-maya/tree/mainline/.github/workflows),
and [Blender](https://github.com/aws-deadline/deadline-cloud-for-blender/tree/mainline/.github/workflows)
patterns. Python 3.13 runs semantic-release in the bump check; PyPI uses the build
Python version returned by the shared tag-validation workflow.

Houdini resolves a source SHA because its existing GUI workflows accept a commit,
where other DCC GUI workflows accept a tag. Preparation is verified for every
publication, including when Conda is already ready, to prevent a race with GUI tests.
PyPI runs before the GitHub completion marker so upload failures remain retryable.
The shared readiness timeout is configurable per DCC; Houdini initially uses
Nuke's 28-day window, pending measurement of Houdini promotion latency.

## Recovery and rollout

- Let any release using the old combined workflow finish before merging this change.
- To recover failed tests/builds or prepare a historical pending tag, dispatch
  `Release: Prepare` on mainline with its existing tag. Do not move the tag.
- To retry publication, dispatch `Release: Publish` on mainline with that tag, or
  rerun the failed job in the existing run. There is no Conda-readiness bypass.
- If Conda stalls, repair/review the recipe and promotion before retrying. Inspect
  the readiness summary for the version, missing platforms, and elapsed wait.
- Existing releases already published by the old workflow are skipped. An old
  pending release needs a successful new Prepare run before this workflow publishes it.

The first full production release through these workflows still needs observation.
Failure/stall CTI ticketing is separate follow-up work; this change reports failures
in Actions but does not claim EC-1/EC-3 are fully complete.
