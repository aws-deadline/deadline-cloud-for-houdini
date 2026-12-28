## 0.7.18 (2026-12-28)

### Features
* Houdini 20.0 and later now get current boto3/botocore and `deadline` 0.61. Houdini 19.5 and 20.0 builds that use Python 3.9 get their own dependency folder (`python/deps-py3.9`). The installer sets it up when you select those versions, and it is added to `PYTHONPATH` only for Python 3.9 Houdini. (#464)
* Submission validation now refuses an FFmpeg Encode Video node that uses Houdini FFmpeg with a codec Houdini's ffmpeg doesn't include, such as `libx264`. Before, the cook failed at its last step after every task above it had already run on the farm. The new validation reason is `video_codec_unavailable`. (#456)

### Bug Fixes
* A system install on Linux and macOS now copies the submitter package file into every Houdini installed on the machine. Before, it used fixed paths (`/opt/hfsX.Y` or `/Applications/Houdini/Current`), so the ROP submitter and PDG scheduler often failed to load without any error. (#458)
* Submission validation now refuses any PDG step with Cache Mode set to Read Files, even if its output files aren't on disk yet. Before, such a step's work items failed on the workstation and the rest of the graph was submitted without that step's work. (#455)
* Fixed native warning prompts that could get stuck behind the ROP submitter dialog, and fixed named-pipe validation on Windows. The ROP submitter dialog is now modeless, opens again as the same dialog for the same node, and closes when the node is deleted. (#440)
## 0.7.17 (2026-12-04)

### Bug Fixes
* pip installs of this package can now use deadline 0.61. That version fixes a `TypeError` in job submission with job attachments and in the `deadline job download-output`, `deadline job download-input` and `deadline manifest` commands. The error happened when a queue's job attachment settings had new fields from the service. (#451)
## 0.7.16 (2026-12-01)

### Features
* The Job attachments tab has a new Excluded input paths box, and you can also set the DEADLINE_HOUDINI_EXCLUDED_INPUT_PATHS environment variable. Use either one to keep input paths the job doesn't need out of the upload. (#442)
* Added a "Skip output folders, keep loaded caches" checkbox, off by default. Turn it on to leave the folders a job renders into out of its uploaded inputs. (#442)

### Bug Fixes
* Inputs under the scene's folder, written as $HIP/..., are uploaded again, so jobs no longer fail on the farm with missing files. Each auto-detected input is now attached as the path its own parm evaluates to, and relative expressions are evaluated on the correct node. (#442)
* The Deadline Cloud panel now follows the ROP shown in the Parameters pane. Before this fix, after you selected another ROP or opened another scene, the panel kept showing the first ROP's settings, and Submit built the first ROP's job. (#443)
* Path mapping now applies to SOP file parms that USD opens, such as the USD Import SOP. Before this fix, scenes submitted with paths from another machine (for example, Windows paths rendered on a Linux worker) failed to cook with "Invalid source" errors even when a path mapping rule covered the path. (#438)
* The PDG scheduler's Farm menu no longer shows an error when a farm has no display name, which happens with farms you reach only through a queue or fleet membership. Those farms are now labeled with their farm ID. (#434)
## 0.7.15 (2026-11-19)

### Features
* The Houdini submitter installer now also installs the experimental Deadline Cloud PDG Scheduler. It is off by default. To turn it on, set "enable" to true in `pdg_scheduler/deadline_cloud_pdg_scheduler.json` in your install folder. You don't need to reinstall. (#428)
* Experimental: the Deadline Cloud Scheduler TOP node can cook a whole TOP network as one Deadline Cloud job. Each schedulable TOP node becomes a step and each work item becomes a task. You can start a cook from TOP Cook or from the node's new Submit button, which checks the whole job first. The node has the same job, Job Attachments and Host Requirements settings as the Deadline Cloud ROP. (#423, #422, #419, #418, #414, #407, #406, #405)
* Experimental: before anything is uploaded, the PDG scheduler refuses a graph that can't run as one Deadline Cloud job, and says why and how to fix it. It checks for unsupported graph shapes, in-process, service and command-server nodes, scheduler overrides, outputs already cached on disk, and file paths a worker can't reach. (#409, #410, #412)
* Experimental: on the Deadline Cloud Scheduler TOP node, you now pick the farm and queue from menus. Login and Logout are hidden, as on the ROP, because the login dialog can crash Houdini on macOS. (#426)
* Experimental: each PDG cook writes a debug record (log, job shape, scene-read matching and final outcome) to `<working dir>/pdg_debug/`, which helps you troubleshoot failed cooks. (#417)
* Experimental: the Houdini adaptor can now run PDG work items on workers. It downloads each item's payload, maps its paths, runs it, and publishes its outputs. ROP jobs don't change. (#420)

### Bug Fixes
* Fixed `SyntaxWarning: invalid escape sequence` messages printed when the submitter loads on Python 3.12 and later. A future Python version would have turned these into errors that stop the submitter from loading. (#415)
## 0.7.14 (2026-09-23)

### Bug Fixes
* Fixed an issue where the `HOUDINI_USER_PREF_DIR` environment variable was not being honored for the Houdini 22.0 packages directory. The packages directory now correctly defaults to the `packages` subdirectory at that path when the variable is set, matching the behavior for other Houdini versions. (#392)
* Fixed AWS Console sign-in failing to authenticate from the submitter. The minimum `deadline` dependency has been raised to 0.60.4, the first version that declares the `console` extra (0.60.1-0.60.3 do not), and the submitter bundle now ships an `awscrt` that is loadable by the bundled Python. The `console` extra is requested only when building the submitter bundle, not by this package's own dependencies, so installing `deadline-cloud-for-houdini` with `pip` continues not to pull in console support. (#394)
* Improved the license error message when Houdini license issues are detected. The error now includes actionable remediation guidance with links to the licensing guide and service quotas page, and correctly surfaces the detected error cause instead of showing a generic message. (#393)
* Fixed the dev submitter installation script failing to resolve dependencies correctly for Python 3.9 targets by switching to `uv` for dependency resolution. (#396)
* Fixed the bundle build to enforce that the `deadline[console]` extra is always included, preventing silent failures where console support could be missing from the built bundle. (#395)
## 0.7.13 (2026-08-12)

### Bug Fixes
* Fixed a crash during LOP file path remapping when encountering keyframed or locked HDA parameters. Previously, a single uncooperative parameter would abort path mapping for the entire scene. Now such parameters are skipped with a log message, and path mapping continues for the rest of the scene. (#388)
## 0.7.12 (2026-08-10)

### Features
* Added support for Houdini 22.0. (#381)
* The submitter now enables the deadline-cloud-v2 Conda channel, fixing package resolution failures when submitting Houdini 22.0 jobs to queues using the deadline-cloud channel. (#386)
* Added a headless HoudiniSubmitter built on the unified BaseSubmitter, allowing host-agnostic consumers (such as AYON) to drive Houdini submission without a GUI via `get_submitter_for_host("houdini")`. (#360)
* Migrated the render submitter to the new Qt-based deadline-cloud submitter dialog and the `start_job_submission` API from deadline-cloud 0.60+. (#372)
* Pre-GUI hooks are now executed in the Houdini render submitter before the submit dialog opens, allowing studios to pre-populate dialog fields from their own pipeline logic via `DEADLINE_HOOKS_DIR`. (#364)
* USD scene dependency detection now discovers all inputs and outputs of USD scenes, improving automatic asset attachment for jobs. (#343)

### Bug Fixes
* Fixed a segfault in hython caused by eagerly importing Qt/PySide when only the headless job-bundle code path was needed. Qt UI modules are now lazy-imported. (#366)
* Fixed incorrect path mapping for USD sublayer nodes. (#355)
* Fixed an issue where the conda package Houdini version did not match the application Houdini version, which could cause version mismatch errors during rendering. (#353)
## 0.7.11 (2026-03-09)


### Bug Fixes
* handle AccessDeniedException when user lacks GetFarm permission ([`7fdc64c`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/7fdc64cda2d436e6cc320034af8701e8490daab6))


## 0.7.10 (2026-01-19)


### Features
* **log**: add path mapping logging for $JOB and $POSE env variables (#328) ([`3f71e05`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/3f71e057ddf2c15f862054edb6663689be4eb4e6))

### Bug Fixes
* detection of locked HDAs didn't follow fetch nodes (#333) ([`b7897e1`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/b7897e1d6a0ebacd04da5e6764e9537013fcec14))
* aws credential error message on node creation is not actionable (#309) ([`5a702a9`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/5a702a97d163441530e664242e1f9528cd515b63))
* unhelpful error with multiple deadline cloud nodes in the network (#308) ([`ede0b1b`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/ede0b1bd228a6000d01dbc6a3b2467709efad55e))


## 0.7.9 (2025-09-15)


### Features
* Added Houdini 21.0. (#297) ([`fd1444e`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/fd1444efed0d058b8cd56f7d4931727083ffaf9d))

### Bug Fixes
* Scenes with wedge nodes fail to render ([`4b34f2f`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/4b34f2feecb1fe799ccac227b9db2c0b835a632b))

## 0.7.8 (2025-07-24)



### Bug Fixes
* System installs have no default path ([`42a3454`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/42a3454338ab3c77e783f84233951bb3ca9ab7ef))
* properly clean up env vars created by the installer ([`a283647`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/a28364709357c20f66de19366e11e01a76a70f5f))
* remove tmp install directory after installation (#266) ([`6dcfccd`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/6dcfccd721c94976799ba13a4ff38fcc1bf0b917))

## 0.7.7 (2025-05-26)


### Features
* add Redshift pathmapping support (#261) ([`79a7531`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/79a753170dea011b4ce71549af84b581e01a67b0))

### Bug Fixes
* `Path not available` errors due to Environment Variables not being pathmapped(#259) ([`ea16801`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/ea16801e1ccc4faf183d20b5fe8746a15aea259d))
* ROP geometry nodes not being evaluated (#257) ([`cd02e83`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/cd02e83cf4bf686cd2474c395fae76972ac6bb14))

## 0.7.6 (2025-04-14)


### Bug Fixes
* bug that caused unhandled exceptions during file parsing (#235) ([`c304bca`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/c304bca9ca54ed2ad3e15bf5536877b80c8988f7))
* job attachments tab showing unevaluated and evaluated entries for same file (#234) ([`8582f6e`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/8582f6e2269ac70aad8a773dce63cf7c979d99b0))
* **submitter**: do not stop finding job attachment files if a node's filename parm could not be evaluated (#225) ([`cfe4425`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/cfe442535a6e9e09f707393ef816aaeb4a712003))


## 0.7.5 (2025-01-13)


### Features
* **adaptor**: Add HYTHON_EXECUTABLE environment variable  (#202) ([`aed5d1c`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/aed5d1c69f16f2c061831f9f9323090eff676b58))

### Bug Fixes
* **installer**: fix installer system installs (#203) ([`bd591cd`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/bd591cd32af8b86c7222c9c4fe98af360d182a93))

## 0.7.4 (2024-11-21)


### Features
* installer component support for Houdini 20.0 and 20.5 (#192) ([`244bc71`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/244bc7130999f38e5d408b0e845939411b09d2a4))

### Bug Fixes
* detect ROP USD Render output directories (#190) ([`fbeb81d`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/fbeb81df89944f6164d58835fb72cee37a3019b4))
* add deadline cloud soho script (#189) ([`f88974f`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/f88974ff8b79fced74c145f53821b1542f75092e))

## 0.7.3 (2024-10-11)


### Features
* add 20.0 and 20.5 dev installation (#173) ([`81a9d73`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/81a9d7385f7f80a04919db2ec359a8490377f8d2))


## 0.7.2 (2024-06-27)



### Bug Fixes
* fail when mantra license error is seen (#164) ([`6012e2b`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/6012e2b2859abf9f08db702022e571e7d9a35d36))

## 0.7.1 (2024-06-19)


### Features
* capture files with time-based variables for job attachments (#162) ([`55d1a6b`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/55d1a6b9b991f4f648e1eaf135b3f15ea55e514f))


## 0.7.0 (2024-05-29)

### BREAKING CHANGES
* run simulations sequentially (#149) ([`084553c`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/084553c5ab74921e6a33715540066ebeca4ac8f4))

### Features
* add help text for various fields (#156) ([`a9154b9`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/a9154b9d19a358b9bed47f52e757a74c91eadd00))

### Bug Fixes
* parse files no longer removes manually added attachments (#153) ([`a0c0988`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/a0c0988b2e9321edf92e4559aa9df7ed08682e6e))
* add missing submission telemetry event (#158) ([`f1ec97d`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/f1ec97d16312fbb950308ae3b5d0a88b4e98b36e))

## 0.6.3 (2024-05-22)



### Bug Fixes
* apply farm ID and queue ID settings correctly (#151) ([`1f7a8f4`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/1f7a8f44bd357223247c928a3da9903d213d221c))
* improve error messages when farm or queue ID not defined (#148) ([`48ee027`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/48ee027b1e7a2b3a81735a0205ffcd97ac37305e))

## 0.6.2 (2024-05-08)



### Bug Fixes
* output directory detection (#144) ([`4042fb5`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/4042fb517862c650d206b89072cb80fee3fb7308))
* pass through log verbosity (#141) ([`24ff283`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/24ff2833e01e4ba85e5bffd255bc6fcaf0644e85))
* verify Deadline Cloud render node input exists before submitting (#137) ([`4154518`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/415451872c531b3f69849378d716c9c191c07b8c))

## 0.6.1 (2024-05-01)



### Bug Fixes
* Windows pathmapping rules (#135) ([`d24499d`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/d24499d503846b6c63c786aa1a4c80890108d03e))
* improve error message for expired credentials (#131) ([`c69ea0b`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/c69ea0bdb40190d286d4e36ccfefc5efb0f1fafd))
* handle directories, references, and unnecessary files (#132) ([`0a909b3`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/0a909b3485966eb177a9088fb5342dcc880db474))
* adaptor wheel override (#128) ([`f4260e5`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/f4260e5aff9005422d741421178d737a811ca662))

## 0.6.0 (2024-04-01)

### BREAKING CHANGES
* public release (#104) ([`4023c1b`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/4023c1b629d171b8d435d009c60fe5d85b75e9dc))


### Bug Fixes
* include the adaptor deps in the package (#99) ([`c3caa57`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/c3caa5766310bb49ac87190c24be049829609579))
* safely handle potential deps when not submitting step deps (#106) ([`99f9285`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/99f9285968dbbee1ddf946ddfa503192212b6bec))
* re-add step dependencies, limit deadline-cloud input nodes, fix single step renders (#105) ([`23e4173`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/23e4173e730cbe58e2e812b5653e3567685ab8b4))
* include deps with openjd adaptor package (#103) ([`24ffda6`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/24ffda6c280014584e72e3572e10ba62a10e1b63))
* incorrect package name in create adaptor script (#102) ([`87f36e3`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/87f36e3d9e1c10c86068b6d3ffee4b47091fc0b6))

## 0.5.3 (2024-03-27)



### Bug Fixes
* differentiate between required and optional init keys (#100) ([`c2dd76b`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/c2dd76b34be516c0781a370c97e2d353d0f9b7f5))

## 0.5.2 (2024-03-26)


### Features
* Additional renderers and Wedge support (#52) ([`cad0931`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/cad0931c60b1bc42117ed8d1c3233925ecd42e26))
* Adds telemetry events to submitter and adaptor (#89) ([`96e3c44`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/96e3c44e85bda47dfb59fae9580485e1592316c0))

### Bug Fixes
* include deadline-cloud in the adaptor packaging script (#97) ([`fc2cb3d`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/fc2cb3d619126fb9ca291ec090fa297b773fe558))
* throw error on out of bounds wedgenum (#96) ([`cc6aed9`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/cc6aed9a16a1a4152ed625738d351d20a5fbf885))

## 0.5.1 (2024-03-15)

### Chores
* update deps deadline-cloud 0.40 (#87) ([`92497cf`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/92497cf0f3d116249f0c126bbbe30902286dd0b1))

## 0.5.0 (2024-03-08)

### BREAKING CHANGES
* **deps**: update openjd-adaptor-runtime to 0.5 (#83) ([`d661bdf`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/d661bdfd993733fdf401a3ffe34c23ba7dc8ca19))


### Bug Fixes
* make 0 the min for failed tasks and retry limit (#79) ([`aeba186`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/aeba18620d7f3ac8ba4c177de547f6ace5856b9a))
* use proper rez syntax for RezPackages (#77) ([`f1cd928`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/f1cd9287e910d7e47adaff04b782312a36a561be))

## 0.4.0 (2024-02-21)

### BREAKING CHANGES
* Create a script to build adaptor package artifacts (#66) ([`d4f39a2`](https://github.com/aws-deadline/deadline-cloud-for-houdini/commit/d4f39a2e4bc959e5edb326d42c87e81bdfb6bfa4))



