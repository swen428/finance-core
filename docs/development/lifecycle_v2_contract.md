# Lifecycle v2 contract

This opt-in API supports its original `offline-synthetic` scope and explicitly
registered single-host scopes. The single-host extension binds every current
operation to durable trusted instance authority. Release publication, consumer
installation and actual runtime activation require their separate approvals.
Migration 062 contains the prepared-finalization control tables. The single-host
extension uses the existing authority history and the complete 001–062 ledger.

The additive [native effective-ledger read contract](effective_ledger_v1.md)
defines an explicit opt-in current-fact collection, history, export, separate
currency summaries and version-bound read-only reconciliation candidates. It
preserves this lifecycle's financial, evidence and runtime boundaries.

The separate [daily account and opening contract](daily_accounts_v1.md) adds
explicit typed account bundles. Its registered audit support does not widen
the old expense readers or prepared/native recovery formats.

The root `finance_core.API_CONTRACT_VERSION` remains `finance-core-api-v1` because
its existing exports and behavior are unchanged. `finance_core.lifecycle_v2` is a
separately named, opt-in additive API; consumers must explicitly import it and
bind the installed package, API marker and 062 migration ledger together. This
source change alone assigns no new immutable release or active consumer identity.

`LedgerService` requires the actual `ProductionOwner`, a fixed `RuntimeBinding`,
and a trusted `EvidencePort`. Capture authenticates retained input and original
bytes, including the source timestamp and Asia/Singapore interpretation zone.
Provider requests bind exact source, actor, generation, current proposal/review,
predecessor values, and authenticated edit input. The existing independent v2
response validator and `Money` contract remain monetary authority.

The lifecycle is capture -> propose -> prepare_review -> record_delivery ->
confirm. A delivered card and human action must refer to the same exact review
hash and actor. Reviews expire after ten minutes. Corrections create new versions
of the same economic event; unique source/event constraints prevent duplicate
posting. Exact same-operation retries recover persisted results; a different
operation cannot reuse confirmation rights. Successful receipts say LOCAL_POSTED.

## Single-host runtime scope

`finance_core.lifecycle_v2.single_host_runtime_v1` exposes
`admit_single_host_runtime_v1(config, binding, *, operation_id, approval_ref)`
and the frozen `SingleHostRuntimeAdmissionV1` reference. The reference contains
`binding`, `config_binding_sha256`, `registration_operation_id`,
`registration_version` and `registration_entry_sha256`. Each use matches all
five values against the actual protected history for the trusted configuration.

`RuntimeBinding` retains exactly five fields and the `offline-synthetic` default.
The additional environments are `single-host-synthetic` and `single-host-real`.
Tests of both use temporary synthetic data. Actual real-data use remains subject
to separate operational authorization. A representable binding acquires write
eligibility only through its exact persisted registration and the original
current-owner, ACTIVE, maintenance, schema and transaction checks.

Trusted composition approves the original transition digest, including the
configuration, action `single_host_runtime_admit_v1`, operation ID, complete
prior-state digest and exact versioned runtime context. Registration requires a
known PREPARED, RESTORE_HELD or ACTIVE instance and a verified existing journal
with no pending offline finalization. It preserves the instance state, current
selection and maintenance hold. First registration of a fenced instance is
refused. One configuration has one registered runtime binding. Changes of
generation, actor/client, mode or installation follow an explicit new-instance
configuration route.

`LedgerService(..., runtime_admission=admission)` checks its current owner,
binding and admission at capture, propose, prepare_review, record_delivery,
confirm, prepare_correction and import_verified, including exact-result replay.
The same check runs inside the protected reads for `expected_invocation`,
`lookup_commit_receipt` and `seal_snapshot`. These operations hold the three
service identity fields stable through callbacks and completion. Assignment
while a scoped operation is active is refused. Between completed operations,
assignment remains available and the next operation validates the new values.
An inherited service checks its original
process identity before acquiring its local scope lock, including identity-field
assignment and deletion. A child process must compose its own admitted service.

The shared `production_write_operation` and `lifecycle_write_operation` accept
the same optional `runtime_admission`. A registered configuration requires its
exact proof even for a directly opened application-journal connection. Every
write-capable statement and commit uses the existing dynamic witness to recheck
the persisted registration along with current authority. An unregistered
configuration with the original offline service and omitted proof retains its
existing behavior. A registered configuration refuses an offline downgrade and
the private prepared-finalization write route.

Interrupted registration retains the original pending publication artifacts.
The existing `resume_authority_transition` checks the exact operation, approval,
context, database and pending-intent condition before publication. After durable
completion, repeating the original admission call reconstructs the original
reference and checks its original approved digest. A completed retry can observe
a later fenced record while write admission continues to refuse that state.
Malformed or incomplete pending evidence remains preserved for inspection.

Complete audit and snapshot sealing support registered current scopes. Pure
historical readers retain their existing evidence-verification rules. Local
confirmation still uses the complete original review, authenticated human
action, expiry, version and replay rules. Successful `LOCAL_POSTED` represents
the local commit and checked operation close. Backup availability and recovery
verification have their own application status and acceptance.

Old native closure, prepared journal, protected content and envelope formats
remain explicitly `offline-synthetic`, including after a service is rebound.
Their existing recovery-admission protocol keeps its original scope. A separate
recovery extension must govern promotion of an external single-host instance.

## Read-only confirmation outcome

`LedgerService.lookup_commit_receipt(operation_id, *, review_id,
action_evidence_id)` returns the original `CommitReceipt` for one exact native
confirmation, or `None` when a complete audited read finds no operation with that
ID. It accepts the original exact strings without trimming or normalization.
Operation IDs retain the confirmation API's nonempty string limit of 256 UTF-8
bytes. Review and action identifiers retain their historical exact string domain.

The lookup holds the existing service runtime scope and a genuinely read-only
SQLite operation. A single read transaction verifies the complete evidence and
audit history before recovering the receipt with its original operation, review,
action and runtime binding. Another event kind using the same operation ID, a
different review or action, incomplete evidence and inconsistent history are
refused. An exact original receipt remains observable after review expiry and
later legitimate corrections, with its original fact version, hash and audit
sequence.

The result is returned only after read-transaction rollback, actual connection
close and protected operation cleanup. Failures retain the existing resource and
UNKNOWN handling. The lookup creates no fact, decision, event or confirmation
right and never calls a fresh confirmation path.

`None` describes the audited local read point. An application that durably
recorded a confirmation attempt and then lost its result must retain UNKNOWN
when this lookup returns `None`. Status handling must preserve the original
operation ID and avoid starting a replacement confirmation. The application
journal and explicit recovery procedure own subsequent resolution.

## Authenticated historical reads

The current reader uses indexed records, independent of completed transport
history. It verifies referenced source/provider/publication/human-decision
receipts, canonical values, fact predecessors and audit binding. Complete audit
also covers unused proposals, pending reviews, all fact versions and signed
historical import archives. Imported pending interactions remain non-executable.

`LedgerReader.source(source_id)` accepts the retained lifecycle source ID and
returns a frozen `VerifiedSource` containing authenticated original input, its
hash, actor/client, evidence identity, timestamp and interpretation timezone.
Native sources are checked against the trusted evidence port and original capture
event; imported sources require the independently trusted legacy verifier and
signed retained source capsule. Missing or inconsistent evidence is refused.
Archived-generation sources remain readable; this read grants no current proposal
or confirmation authority and creates no lifecycle decision or fact.

New native captures retain an exact `lifecycle-capture-v2` event envelope with
`format`, original `generation`, and the original `source` DTO. The source DTO,
`source_sha256` (the digest of that DTO), provider request identity and public
`EvidencePort` remain unchanged. Point reads, complete audit and exact capture
replay require the envelope's generation to equal the source row, even for an
archived read. A changed generation column cannot borrow current initial-write
authority. Malformed/unknown envelopes cannot fall back to historical parsing.
Both supported capture formats require exact canonical JSON, rejecting duplicate
keys and alternative encodings of the same parsed object.

Historical plain-DTO capture events retain their original bytes and source hash.
They remain readable and auditable as **generation-unbound history**; their
standalone row generation is not proof of original capture authority. They cannot
authorize a new initial proposal, initial review or first confirmation, including
an already pending initial card. Exact capture replay returns only the original
reference and never upgrades or rebinds the event. Already committed facts remain
readable, auditable and eligible for fresh explicit corrections under the current
binding, with the usual authenticated provider, delivery and human evidence.
An exact committed confirmation retry still observes its original result. A
retained delivery record or proposal reference by itself grants no first-fact
authority. This compatibility restriction must be considered before any separate
consumer upgrade; no automatic recapture, event rewrite or authority backfill is
provided. Independently signed legacy-import capsules keep their existing rules.

The envelope detects inconsistency between a source row and retained capture
material. It does not add an independent authenticity root for generation:
coordinated rewriting of the row, capture and ordinary event chain, or rollback
of their complete state, still requires an external trusted checkpoint to detect.
Historical plain events cannot retrospectively prove their original generation.
Migration 062 adds the prepared-finalization control journal; migrations 001–061
and their historical bytes remain unchanged.

## Prepared native finalization

The explicit `PreparedFinalizationServiceV1` stages one exact delivered review
and pre-registered human action in the local 062 control journal. A
`PREPARED_OFFLINE` operation adds no native fact, decision or event. While it is
pending, supported lifecycle writes remain held; reads may inspect the existing
history. The caller must pin the returned intent hash. Offline apply rechecks the
same review, action, binding and intended append, then writes the native fact,
decision and event once and returns the original `LOCAL_POSTED` receipt. Offline
cancel is permanent for that review/action pair; a new proposal and action are
required for another attempt. If protected close is uncertain, the state remains
pending and its owner/resources stay held for exact inspection or cancellation.

Each prepared operation captures its service once and holds that service's
runtime scope through evidence callbacks, transaction completion and actual
protected close. The owner, binding and runtime admission stay fixed throughout
that lifetime. Replacing the prepared API's service reference affects the next
call, which must independently pass the original offline admission checks.

This path is limited to offline-synthetic personal expenses. It does not provide
an online writer, encryption, independent durability, cross-machine takeover or
production activation. Native closure v1 remains the historical 061 format;
current 062 material uses v2. Native closure material excludes the 062 control
journal and is not a complete application backup. A pending operation can be
read during held restore inspection, but cannot be promoted or used to post.

Each v2 protected operation verifies installed migration artifacts at entry,
then reuses that proof only through its own active connection witness. The proof
binds the exact config, owner, process and session; it is not an ambient context
flag and cannot authorize another operation, copied context, child or owner.
Dynamic file, owner, gate, current-authority, schema, transaction and close checks
remain. Legacy protected operations retain their original verification behavior.

`seal_snapshot` holds one read transaction while validating the complete retained
history, schema and migration ledger, measuring the complete logical database
and copying SQLite through its native backup API. The logical digest includes
all main tables, old posting tables, declared application tables, storage types,
hidden rowids and SQLite sequence rows. It is not an economic-equivalence hash:
a legitimate later legacy posting or other covered content change invalidates
the cut even when the lifecycle fact watermark does not move. SQLite page/WAL
layout is not part of this logical digest.

The destination must be new and under a trusted, caller-owned private 0700
directory without expanded ACL permissions. It is reserved exclusively as a
regular, single-link 0600 file, without following links. Parent and file identity
remain pinned through copying, actual close, independent readback and fsync.
Existing files, dangling links, hard links, unexpected sidecars and detected
replacement fail closed. Failed partial output stays private and is not a
successful cut. SQLite still opens its target by pathname; this guarantee
depends on trusted private-directory custody and cooperative maintenance, and
does not claim an fd-based VFS or protection against malicious same-UID races.

`SnapshotCut` uses `format="lifecycle-snapshot-cut-v3"` and
`logical_digest_format="core-logical-database-v1"`. It retains the exact
record/version/hash set, audit sequence, installation/schema identities and
closed snapshot file's raw `database_sha256`, and requires
`logical_database_sha256` and `source_binding_sha256`. Independent closed-target
readback must match the source logical digest and pass schema, ledger, integrity
and foreign-key checks. `SnapshotCut.from_dict` strictly decodes the complete v3
JSON shape; absent proof fields, old cuts and implicit upgrades are rejected.
The compact authority `cut_ref` binds the complete cut hash and fixed digest
identities without copying the potentially large fact list into the control log.

Private composition must pause intake while capturing its journal and originals
into the same protected cut. This API alone makes no remote-copy protection claim.

Restore first prepares a concrete new instance and generation in durable
RESTORE_HELD, using `prepare_restored_profile(..., new_binding=...)`. Its target
identity includes the complete trusted config binding, runtime binding, held
database inode and exact preparation history entry. Ordinary admission and
current owners cannot open a held instance. A Python object or a successful
`verify_held_profile_evidence` diagnostic grants no future admission right.

`finance_core.lifecycle_v2.recovery.read_held_daily_query_snapshot_v1` reads
the prepared application database and returns the normal Core daily query
snapshot. The installed application supplies independently authenticated
application history and complete generation ancestry. The standard route
accepts only synthetic ancestors. An ordinary-source read accepts one
immediate single-host real generation and requires a trusted `restore_prepare`
approval. Its operation identity commits to the target binding, full cut,
application history, generation evidence and archive publication. A target
prepared with this operation identity cannot be promoted.
Core checks the approval, full cut and original Core evidence in one
Core-owned read-only transaction. It returns a snapshot only after that
transaction closes. The snapshot grants no runtime admission.

For an ordinary application archive intended for manual writer recovery, create
a fresh target and obtain a separate preparation approval. Compute its operation
with `ordinary_write_candidate_prepare_operation_id_v1`, using the exact target,
cut, ordered ordinary generations, application history and verified archive
publication. The prepared candidate can be queried while held. Register the new
generation in the same data scope. Supply `ordinary_archive_sha256` and the
approved ancestry to both manual promotion calls. Their protected transition
binds the publication, old-host isolation and accepted loss interval to that
candidate. The existing read-only preparation retains its original permissions.

A new manual application writer also needs this publication when its registered
target, any declared ancestor or the source verified in the held database uses
the ordinary single-host environment. This check runs before reserving a
successor. A matching retry of an authenticated pending or completed admission
uses its recorded context, including for admissions created under older rules.
Existing fencing still governs whether that generation can write.
An existing authenticated live designation or its isolation receipt also keeps
the previously selected successor usable when an old preparation identifier
matches the new naming scheme. A new live designation cannot select a target
prepared with that scheme.

After the old writer is fenced and has actually released its lifetime owner,
`designate_restore_successor` compares the entire source cut against the actual
old database and records one exact successor for that old authority binding.
The `recovery_designate` action requires its own operation and approval reference.
Both live-original and receipt promotion consume this same durable designation.
Another operation cannot designate a second target, even with fresh approvals;
an exact operation/reference retry returns the original designation. A lost or
discarded target does not silently reopen successor selection. An admitted
successor can later perform recovery under its own new authority binding.

`RecoveryAuthority.issue_old_writer_isolation(old_config, restored, ...)` signs
the existing exact designation as `old-writer-isolation-v3`. Its material binds
the namespace, old binding and fence entry, complete target, cut and designation
entry. It contains no fresh retry timestamp or random value, so an exact retry
can recover the same receipt. Old v2 receipts and unbound target strings are not
accepted. The target must be prepared before receipt issuance; a consumer cannot
sign for a name, lose the old root, and later construct a different target.

Promotion requires fresh approval plus the trusted `port` and exact new `binding`.
Under the same target owner/control/profile leases and SQLite transaction, it
rechecks the full cut, installed identity, schema/ledger and complete evidence,
including historical signed archives. It writes the pending transition, rolls
back its read-only use of the transaction and confirms actual SQLite close
before publishing ACTIVE. Cooperative leases remain held through publication.
A close-unknown result retains the pending state and uncertain resources;
ordinary admission cannot use that state. Prior held diagnostics never substitute
for these final checks.

Recovery actions retain strictly validated, action-specific `recovery_context`
in the existing hashed authority history; ordinary legacy history retains its
original shape. This is a control-log extension, not a new SQLite migration.
Generic authority resume cannot complete recovery designation/admission without
their dedicated full validation. Interrupted preparation must likewise retain
the exact v3 preparation context and recheck the target cut before publication.
`resume_held_restore(config, cut, receipt, recovery_authority)` reconstructs the
same originally HELD target without changing authority. A receipt-free live
caller may instead supply `old_config` by keyword; exactly one complete route is
required. The descriptor's advisory status is `RESTORE_HELD`,
`RESTORE_ADMIT_PENDING`, `ACTIVE`, or `FENCED`. Pending status takes precedence
over an ACTIVE disk state while its journal remains. Reconstruction authenticates
preparation, full target/file identity, designation and persisted route context;
only clean HELD reconstruction runs the held content diagnostic. Pending and
completed reconstruction grants no content or admission proof. Status may become
stale and never controls publication.

`resume_restore_promotion` repeats the protected content and evidence checks for
the caller's exact pending operation, approval and route. A completed retry
only observes its original entry/current state: it creates no second admission,
does not force a later legitimately changed ACTIVE database back to the old cut,
and cannot revive a subsequently fenced instance.

A signed receipt permits recovery when the old root becomes unavailable after
designation and signing. It cannot prove isolation of a machine lost before
fencing or signing. The one-successor guarantee assumes one trusted, unrolled-back
old authority lineage, trusted configuration/approvals and cooperative local
locks. Cloning or rolling back complete roots/keys requires an independent
checkpoint and deployment trust outside this candidate. Off-machine copies,
key custody and complete machine-loss recovery remain separate acceptance gates.

Impact: new lifecycle callers, trusted private evidence-port composition,
application schema inventories, migration resource manifest, snapshot manifests,
restore/admission state replay, and focused synthetic tests. Historical public
posting APIs and migrations remain available. Installed combination validation,
independent reviews, hosted validation, release and activation are separate gates.

Exact committed operation retries are resolved before current-card expiry and latest-proposal
checks. They authenticate the original action/review/operation and verify the
original fact/decision plus that record's retained commit inventory; they return
the original receipt even after a later correction. A different runtime binding,
actor, action, review or operation cannot borrow that result.

Proposal/correction retries authenticate the retained original request and compare
its exact reply evidence, reason, expected version and operation. They do not
rebuild an old request from the latest record state. A matching old retry still
returns its original proposal/review after a later legitimate correction;
changed input requires a new observation and operation. Retained reply reads and
complete audits enforce the same raw-text SHA-256 condition as initial writes.

Complete audits enforce both directions between retained capture/proposal/review/
delivery/confirmation events and their owned rows. Every native confirmation maps
to exactly one fact version and decision; every decision/fact maps back to its
exact event, operation, review, action, hash and sequence. Historical import
completeness additionally uses the independently authenticated retained archive
union. Ordinary reads inspect only the selected record's indexed history; the
complete inventory runs on startup, daily audit, snapshots and restore checks.
These checks detect missing owned rows against retained evidence. They cannot
detect rollback of **all** relevant state to a previously valid complete prefix
without an independent retained checkpoint. No external commit anchor is added
or claimed by this candidate.

Full logical scans and complete evidence audits occur at explicit snapshot and
recovery boundaries. Ordinary point/history readers do not scan the whole
database. Boundary cost grows with retained data and may require deterministic
sorting; prior benchmark results do not establish the cost of this protocol.
The source contract defines required behavior, not a claim that a particular
candidate has passed its focused, installed, independent-review or hosted gates.

Controlled opening decisions with current ordinary movements use the explicit
[daily account bundle v2 protocol](daily_accounts_v1.md#explicit-controlled-opening-changes-with-existing-movements).
They retain the original single-fact guarded finalization, migration ledger and
root API. Registered source and independent snapshot audit dispatch the exact
v2 proposal/review/fact formats, including incomplete pending-only material.
The old complete personal-expense readers still refuse daily facts; they never
ignore a dependency map to return an incorrect balance.
