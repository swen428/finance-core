# Public validation and release contract

## Candidate checks

Finish focused local validation, freeze the current protected-main base and
candidate head, and complete independent exact-diff reviews before publishing
the final candidate. Every validation lane explicitly checks out that head;
it must include the frozen base. GitHub's default PR merge commit remains an
event/workflow identity, not the tested source identity. See the official
[PR event semantics](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#pull_request).

PR validation runs Python quality checks, the complete sharded Python inventory
and its aggregated inventory/timing proof. The quality job runs the focused
public CI security guards before the five complete Python shards may start.
These checks use the host's canonical temporary directory and preserve the
existing runtime/custody assertions. A failed guard blocks the shards instead
of waiting for the full inventory to expose a bootstrap-test failure. The
Bridge runs when its inputs or
the CI/build/dependency controls change. A PR with no Bridge requirement may
have a skipped Bridge job; a required Bridge may never be skipped. All Actions
remain pinned and all fork execution uses read-only permissions without secrets
or persisted checkout credentials.

All required Linux control and Python validation jobs select Ubuntu 24.04
explicitly, matching the existing platform assertion. This prevents a moving
`ubuntu-latest` label from selecting a different operating-system release.
The Bridge retains its established `bridge (ubuntu-latest)` display name and
explicit Ubuntu 24.04 runner mapping.

The required `validate` job depends on classification, quality, Python tests,
Bridge, the aggregate report and the bounded `candidate-package` job. A failed, cancelled or missing required result
blocks validation. Reporting is required because downstream consumers verify
its job identity and success as part of their release evidence.

The final `validate` job also requires matching classification/checkout
identities and uploads `candidate-validation-v2-<run>-<attempt>`. The record
contains repository, PR, event/run/attempt, frozen base/head, actual tested
commit/tree, workflow ref/commit/content digest, Bridge scope and all grouped
required results. Every source/build/provenance check uses the same candidate
head. Changes to the Application review or its compatibility export packages
also require both Bridge systems.

The read-only `candidate-package` job is part of this same initial graph, with
Ubuntu 24.04, Python 3.12 and a 15-minute ceiling. It builds wheel and sdist using
hash-locked development dependencies and `build --no-isolation` from an isolated
copy of the exact committed Git archive. It checks every tracked blob, working
source byte/mode, complete Core/resource membership and both distribution bytes.
Its `candidate-package-v1-<run>-<attempt>` artifact includes the distributions,
tracked source inventory and recipe/hash receipt. The receipt is always
`BUILT_NOT_VALIDATED`: upload supplies candidate build identity, not release or
validation approval. Final `validate` additionally requires matching package-job
identity, successful package result and the actual uploaded artifact ID/digest;
the independent verifier reads that metadata from GitHub. Consumers must still
verify the downloaded package/receipt bytes and the successful complete graph.
No future artifact ID, tag, release, consumer admission or activation is created
by this source contract.

The same package job additionally performs mandatory pinned native-age
qualification and prepared-envelope execution from that exact wheel and a
separately installed sdist, outside the checkout. It uploads the separate
`prepared-envelope-acceptance-v1-<run>-<attempt>` artifact, binding candidate
identity, receipt and both distribution digests, actual platform/tool versions
and hashes, and required executed positive/negative/source-free/large-frame
outcomes. Missing tools, skips or incomplete outcomes fail the job. Each Python
shard also prepares its own task-local qualified tools for the actual native
tests. The full workflow requires 12 jobs, including both Bridge systems
and all five qualified Python shards. The existing OCR/media minima apply.
The package receipt remains `BUILT_NOT_VALIDATED`, and the exact
`candidate-validation-v2` schema and package fields apply to the new graph.

The Core independent candidate verifier additionally checks actual native
acceptance ZIP bytes and package receipt/digest correspondence. Source pins
reuse the already authenticated fixed age archive/proof identities; matching
those bytes is not a platform runtime result. Final candidate Linux runtime
and both installed closures must execute before merge. New native-age,
prepared-content/envelope/store, crypto resource and related test inputs require
matching Bridge scope in workflow and independent verification. See the
[prepared-envelope contract](prepared_envelope_v1.md).

Independent AI parser/lineage/validation modules and their packaged
`resources/independent_ai/` policies also require both Bridge systems, including
modification, deletion and rename. The workflow and independent candidate
verifier classify the same paths; a policy-only edit cannot skip that matrix.

The opt-in `lifecycle_v2/daily_v1/` subtree and its account contract/lifecycle
tests, support module and installed probe also require both Bridge systems.
The shared `instance_admission/sessions.py` guard and dedicated daily evidence
callback-scope acceptance test require the same matrix.
The shared `lifecycle_v2/reader.py` selector, its private `_audit_rows_v1.py`
helper and `test_lifecycle_audit_rows_v1.py` acceptance tests require that matrix
also when changed in isolation.
Workflow classification and independent verification cover modification,
deletion and rename in either direction. A test-only change to this acceptance
cannot omit the corresponding Bridge proof.

One successful attempt-1 complete PR run for that frozen candidate is the
normal authoritative V2. Immediately before protected merge, use the reviewed
verification tool with the reviewed identities, for example:

```text
python scripts/verify_candidate_validation.py --repository OWNER/REPO \
  --pr NUMBER --run-id RUN --base REVIEWED_BASE_SHA --head REVIEWED_HEAD_SHA \
  --output-dir NEW_EVIDENCE_DIRECTORY
```

This read-only check fetches the current PR/main, immutable commit/workflow
records, exact run/attempt/job inventory and that run's proof artifact. It
verifies the downloaded artifact digest, candidate and synthetic-merge tree
binding, workflow bytes, applicable Bridge scope and every required job result.
The current verifier requires all five indexed pytest jobs and their
successful native-age preparation steps. Use the frozen verifier and exact
11-job expectations for historical four-shard v2 evidence.
It rejects changed base/head, missing/failed/cancelled/duplicate jobs, stale or
foreign proof, incomplete changed-file inventories and workflow mismatches.
The artifact alone is insufficient. Its receipt is a point-in-time observation;
if delivery waits, refresh it before merge. Strict branch protection and an
exact-head merge submission remain required to close the final drift window.

Do not routinely dispatch a second unchanged full run after that verified PR
run. Manual full validation remains available for an explicitly authorized
recovery or diagnostic plan; it is not normal PR evidence and cannot silently
replace a failed or stale proof. A failure preserves its evidence and requires
the scoped repair/review/validation authority for a new attempt. Changing a
branch or candidate does not erase the failure history. This contract's
introducing change must meet its pre-existing full-validation requirements;
it cannot use the proposed optimization to lower its own acceptance.

## Release proof

Every push to protected `main` runs both Ubuntu and macOS Bridge jobs, including
pushes that only change Python, migration, dependency or documentation paths.
This produces complete evidence for the exact landed release commit. A manual
run also exercises the complete matrix but is diagnostic; it does not replace
the push-event evidence accepted by consumers.

Before publishing a new release, require a successful attempt-1 `push` run on
the exact protected-main commit, with this exact successful job inventory:

- `classify`, `quality`, `pytest (0)` through `pytest (4)`
- `bridge (ubuntu-latest)`, `bridge (macos-15)`
- `candidate-package`, `pytest-report`, `validate`.

Preserve its run/job identities and workflow digest. PR checks alone are not
release evidence. A failed or cancelled authoritative run requires stopping and
recording the cause, followed by a newly approved candidate/validation plan;
do not manufacture a qualifying result by rerunning an old attempt.

Build and inspect the wheel, source distribution and Bridge from the exact
clean commit. The release manifest binds that commit, API version, complete
migration ledger and every artifact's name/size/SHA-256. Separately verify that
the annotated tag points directly to the same protected-main commit. The
published GitHub release must use that tag and carry exactly the approved
manifest and artifacts, with matching names, sizes and SHA-256 digests. Retain
the tag-object and release-asset verification as part of the release proof;
manifest validation alone does not prove the tag identity. A consumer must
verify the live tag and release assets against its fixed release identity
before acceptance. Obtain explicit approval for the new release identity
before publication. Preserve all published versions and their tags/assets
unchanged.

## Protected merge approval

Independent specialist reviews and explicit owner approval bind the exact
candidate. The live repository protection must also be satisfied without
administrator bypass. If required approvals cannot be supplied by eligible
non-author reviewers, stop with the concrete candidate and propose a separately
approved protection/approval design; do not silently reduce the requirement.
Check the approved settings against their live readback before each delivery.

## Consumer handoff

Provide the published identity and complete push validation evidence to the
consumer's separate dependency-upgrade task. Its trusted allowlist must admit
the exact new lock before a candidate consumes it. Verify independent package
installation and the fixed Python/Bridge combination; mismatched release,
artifact, API or ledger identity must fail before installation or use.
Publication and a consumer dependency upgrade do not authorize live data,
provider access, runtime installation or activation.

## Actual Linux receipt OCR acceptance

The existing `bridge (ubuntu-latest)` job selects Ubuntu 24.04 x86_64 explicitly,
retaining its established job name and all ten expanded validation identities.
It installs distro Tesseract, prepares hash-locked language resources and a
service-owned private 0500 executable, and runs the mandatory actual acceptance
in `tests/test_linux_receipt_ocr_acceptance_v1.py`. Missing platform, resources
or configuration must fail with `FINANCE_LINUX_OCR_REQUIRED=1`; ordinary test
skips do not constitute this acceptance. OCR sources, tests, fixtures and asset
locks require Bridge scope, including their deletion or rename. Workflow and
independent candidate verification recompute the same complete changed-path
classification. See [the pinned Linux OCR contract](linux_receipt_ocr_v1.md).


## Actual Linux receipt media acceptance

The existing mandatory Ubuntu 24.04 Bridge lane also runs the actual bounded
receipt-media worker through `tests/test_receipt_media_vectors_v1.py`. It uses
the exact hash-locked optional `media` dependencies and the separately pinned
local Tesseract preparation. `FINANCE_LINUX_MEDIA_REQUIRED=1` makes a missing
platform, decoder or OCR configuration fail; the JUnit inventory must contain
exactly 52 named tests (the archive check, all 49 archived media cases and two
generated large raster cases for JPEG and PNG), each executed with zero
skips/errors/failures. A fresh non-root account owns separate pinned
OCR assets, with no effective/permitted capabilities and verified UID/cgroup
process headroom before the bounded worker starts. The test account cannot
write the checkout or dependency environment. The lane preserves
its admission receipt, JUnit and bounded synthetic original/PNG/result evidence, including failure
records, as `linux-media-acceptance-<run>-<attempt>`.

### Hosted bootstrap failure and recovery boundary

Linux dependency preparation selects the official Ubuntu HTTPS archive and
security mirrors, in that priority order, through the ephemeral runner's existing
`/etc/apt/apt-mirrors.txt`. It first requires that the runner's APT sources actually
use that mirror file. Suites, components, signing keys, `Signed-By` and signature
verification remain unchanged; no new trust source is added. Bounded same-runner
DNS diagnostics are informational because APT can still acquire through another
mirror. Actual signed index acquisition remains mandatory: `--error-on=any`
refuses incomplete updates, including transient errors, before installation.
Acquisition has no automatic file retries and 20-second HTTP/HTTPS transport
timeouts. Failed mirror publication, update or installation stops before pinned
OCR preparation. The existing 15-minute job bound and every actual OCR/media
and Bridge acceptance requirement remain unchanged.

Two earlier Linux jobs failed fetching the Azure mirror during dependency
preparation, before executing those acceptance stages. Their retained errors do
not prove a global DNS outage. Local shell tests exercise the actual workflow
step with fake system commands to verify routing and failure ordering; they do
not establish runner connectivity or native Linux acceptance. A corrected
candidate still requires both actual Bridge jobs and the full validation graph.

Run `37709785108`, attempt 1, used candidate
`c0b8ad02a22b23939631b0734843b357f0a28d07`. The existing Linux OCR acceptance
completed all 13 tests without skips, failures or errors. The media stage then
failed before its worker started: the `financemedia` account received
`Permission denied` executing the checkout's `.venv/bin/python` (exit 126). All
49 media cases were not run, and no image decode or media OCR operation took
place. The uploaded media artifact contained only the export-state receipt, so
this run is not media acceptance.

The same run's Python shard also refused the new synthetic media archive
because its exact path/hash was absent from the public binary-fixture registry.
The corrected registry admits only the reviewed archive digest; private-data
checks remain active, with narrowly identified image-format language excluded
from name matching.

The recovery bootstrap takes a root-owned, read-only snapshot from the exact
candidate commit archive and Git tree/blob/mode inventory. The Bridge selects
Python 3.12.14 on Linux and 3.12.10 on macOS, whose supported arm64 installer
was used by the first run. Linux binds the original canonical setup-python SDK, including
its official interpreter and libpython digests, and creates a fresh hash-locked
venv in `/opt/finance-media-<run>-<attempt>/runtime`. It neither relocates the
SDK nor rewrites its binary or dynamic-loader search path.

Toolcache paths cannot be assumed read-only. A bounded SDK/path preparation
adds only the media account's numeric-UID access ACL with `setfacl --no-mask`:
explicit precomputed numeric read or read/search permissions (`4` or `5`)
without write, preserving every other principal's raw and effective rights,
the existing mask and default ACL. Conditional `X` is not used: GNU ACL checks
raw execute bits, which can differ from the effective file mode. An insufficient existing mask or mismatched
ACL state refuses preparation; it is never widened to produce a pass. The
`financemedia` account then checks effective source/runtime/SDK permissions,
exact Python version and prefixes, interpreter and actual mapped libpython
identity, and the actual pinned worker identity before OCR preparation or media
tests. The environment is explicitly rebuilt without inherited Python or
dynamic-loader settings. This is a trusted, ephemeral CI installation boundary;
SDK and Ubuntu loader/system libraries are not globally immutable to root or
runner administrators, and this is not a general native-code sandbox.

Bootstrap and startup failures are retained as small, read-only receipts
separate from the account-owned synthetic media evidence; the evidence exporter
copies those control receipts under fixed names and bounds.

The original checkout, home and workspace permissions remain unchanged; the
media account does not open them. This bootstrap change resolves the setup
failure only. It does not convert the unrun media cases into a pass. Preserve
the failed run's evidence and validate the corrected, reviewed candidate
against the unchanged media acceptance requirements.

Run `37717084251`, attempt 1, used candidate
`9c9144bb76958253007431001a6bf73921450e2e`. The old Linux OCR's 13 tests and
the exact-commit source snapshot passed. SDK ACL preparation then refused
before startup, leaving all 49 media cases unrun. Its generic receipt did not
identify the offending node; a source-semantics counterexample independently
demonstrated the conditional-`X` mismatch described above. The corrected
preparation retains the same checks and bounded path/comparison diagnostics.
The macOS job also refused the unavailable 3.12.14 arm64 installer. Once both
required Bridge jobs had failed, the remaining expensive work was cancelled;
this run supplies failure evidence, not complete validation. A corrected
candidate still needs actual Linux media acceptance and all required jobs.

Run `37720413872`, attempt 1, used candidate
`2414d25c54b56a7172643c3fb49440be3da208f6`. The exact-source snapshot, Fin-only
SDK ACL and hash-locked runtime preparation passed. The startup receipt bound
the correct interpreter and libpython but refused because `/opt` was writable
to Fin. It was the only writable checked path and was missing from the ACL
ancestor inventory. Preparation now includes every intermediate SDK ancestor,
including `/opt`, while preserving other accounts' permissions and the existing
mask/default ACL. The filesystem root is checked separately at startup. All
49 media cases remained unrun; expensive remaining jobs were cancelled after
the required Linux failure. This receipt is diagnostic evidence, not acceptance.

Run `37721656261`, attempt 1, used candidate
`6783f6aace1dff7b332c36acae965cf152c96628`. The isolated startup, pinned worker
identity and Fin admission passed. Pytest then exited 4 while loading the
unchanged shared conftest, before collecting or running the 49 media cases.
With no explicit `FINANCE_RUNTIME_ROOT`, conftest selected the source snapshot
under `/opt`; the real Core guard correctly refused its globally writable
ancestor. Fin-effective read-only ACLs do not replace Core's stricter runtime
directory-chain contract.

Media acceptance now explicitly configures a separate, exclusively created
Fin-owned 0700 synthetic runtime root at `/tmp/finance-media-core-<run>-<attempt>`
with only an empty Fin-owned 0700 `database/`. The canonical `/tmp` ancestor
must be root-owned and sticky. Before any Core import, startup and the actual
pytest process receive the same runtime setting and call the unchanged
`require_runtime_root()` and `live_database_path()` guards. Both verify the
expected canonical paths, original directory identities, ownership, permissions
and empty database. Source, SDK, venv, OCR workspace and media evidence keep
their existing separate locations. No `finance.db`, seed, SQL execution or
financial runtime activation is part of this setup.

After Fin processes exit, export verifies the original synthetic directory
identities and empty content before removing only the two empty directories.
Unexpected content or lost custody refuses cleanup and retains bounded
diagnostics; already produced media failure evidence remains subject to the
original export limits. Unknown runtime contents are not uploaded.

A real local reproduction uses the same read-only source snapshot and shared
conftest in two fresh isolated processes: the unconfigured unsafe ancestor
fails with the same Core error; the explicit compliant runtime collects the
original 50 named tests and leaves its database empty. Collection does not run
fixtures, decode images or perform OCR, and does not replace exact-head Linux
acceptance. Core policy, conftest and all required media cases remain unchanged.

Media source/worker modules, their unit/vector tests and the whole
`tests/fixtures/receipt_media_v1/` subtree require both Bridge systems for
modification, deletion and rename. The workflow and independent verifier
recompute identical path scope. Neither an ordinary skipped test nor the older
JPEG/PNG staging OCR lane establishes this new worker's actual acceptance.
See [the receipt-media contract](receipt_media_v1.md) for exact received-original,
normalization, actual OCR fingerprint, orientation and refusal semantics. This
is a standalone verified media evidence component; existing financial posting,
transport and managed backup do not automatically consume its records.


### Candidate build-proof version boundary

The package-required graph emits `finance-candidate-validation-v2` and
`candidate-validation-v2-<run>-<attempt>`; the independent candidate verifier
returns `finance-verified-candidate-v2`. It does not reinterpret an older v1
proof as package-complete. Checkout identity remains v1 because its fields are
unchanged. Historical release validation receipts keep their original schema,
exact workflow/job inventory and immutable artifact identities. In particular,
an older consumer's active-release v1 verifier must continue checking its
historical ten-job release proof; it must not add a nonexistent package job to
that historical run. New candidate admission requires a separate consumer
update that verifies candidate v2 and the package build receipt/artifact while
retaining the old active-release rules. No active lock or historical receipt is
changed by this candidate-package source work. Existing consumers pinned to
an immutable 11-job v2 run continue to use its original graph. A consumer
admitting a new 12-job Core identity needs a separate trusted update for the
new graph and its workflow digest.
