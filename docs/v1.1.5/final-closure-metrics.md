# v1.1.5 final closure metrics · worker E (Stage4 profiles + Stage5 acceptance + metrics + radar)

Counted 2026-12-12 against `main@2e9287e91b4e364af6c1a74b7700c5611f9dd87d`
(tree `1cd8c03a38eb8c2dc71384e8487c98aa58bf38e9`) plus this worker's owned
files. Other workers' uncommitted changes were not counted; recount after the
integration commit. "Defined" means a registered case/route/protocol exists in
repo data. "Evidence-graded" means a run receipt or reviewed case backs it.
Defined counts never substitute for evidence-graded counts.

## Stage5: gates are computed from evidence, not fixed strings

`tools/check_v115_acceptance.py` now derives every `release_gates` value from
`GATE_REGISTRY`: a gate closes only when signed (`executor.sig`, OpenSSH
namespace `gles-v114-closure`), unexpired, unrevoked (trust-file
`revoked_receipt_sha256`), independently reviewed (`review.json` + `review.sig`,
reviewer != executor) evidence bundles bound to the evaluated commit/tree
satisfy the gate predicate recomputed from the hash-manifested artifacts.
Artifact environment must match the receipt environment on the gate's binding
keys. Unknown fields are rejected, so a manual `status`/`verdict`/`closure`
field in the receipt or any artifact fails validation instead of closing
anything. Duplicate receipt/execution ids are rejected. The G03
`--bundle/--trust` signed-replay path and all previous JSON keys are unchanged;
`gate_details` (state, per-gate reasons, recomputed facts, receipt states) is
additive. New input: repeatable `--gate-bundle DIR` (requires `--trust`).

Default run (no evidence bundles) computes, from missing evidence:

| Gate | Computed state | Why |
| --- | --- | --- |
| historical_closures | OPEN | no coverage bundle for the 217 retained obligation ids |
| physical_gpu_matrix | OPEN | no physical-GPU bundle |
| engine_business_matrix | OPEN | no engine bundle; G03 scoped review is a subset only |
| provider_evaluation | BLOCKED | no provider bundle; blocked on a real provider + budget + independent scorer |
| final_main_ci | OPEN | no CI bundle bound to this commit/tree |

`technical_ready=false`, `release_authorized=false`. Historical counts verified
through the existing `obligations()`: **25 historical sources, 146 mapped
historical obligations, 60 v1.1.3 ids, 11 v1.1.4 work packages** (217 total).

Gate predicates (recomputed from artifacts, `tools/check_v115_acceptance.py`):

- `historical_closures`: union of `obligation_ids` over reviewed
  `obligation-coverage` artifacts equals all 217 retained ids; unregistered
  ids are rejected.
- `physical_gpu_matrix`: >=2 distinct `gpu_class` values with
  `hardware_kind=physical`, all six strategies, a >=1800s run, thermal state
  and measured `power_w > 0` each, plus >=1 HDR-display observation.
  Software/emulator artifacts are rejected by the predicate.
- `engine_business_matrix`: engines superset of {cocos, unity, godot,
  filament} with `backend=native-gles` and pinned `engine_version`, lines
  G01-G08, orders B01-B20, >=2 distinct complete failure/fallback paths.
- `provider_evaluation`: one reviewed evaluation with frozen >=100,
  flagship >=40, project-loop >=25, responses >=100, P0 illegal = 0,
  first-run rate >= 0.90, false-positive rate <= 0.05, provider/model bound
  in the environment.
- `final_main_ci`: a `success` CI run bound to the evaluated commit/tree
  covering core+engineering+lab with tests passed > 0 and skipped = 0.

`tools/test_v115_acceptance.py` (9 tests, throwaway keys): missing evidence is
not ready with per-gate reasons; a synthetic complete bundle flips only
`final_main_ci`; unreviewed evidence stays `EVIDENCE_READY`; tampered artifact,
wrong commit binding, duplicate bundle and manual status fields are rejected;
expired evidence computes `EXPIRED`; revoked evidence computes `RETRACTED`.
Synthetic bundles prove the computation; they are not release evidence.

## Stage4: profiles built and verified from HEAD

`package_skill.py build --profile` is commit-only by design: it reads Git
blobs (`committed_payloads`) and verifies each blob id, so uncommitted
working-tree changes are never in a profile package. There is no
working-tree profile mode (the bare `build` path is the legacy v1.1.3
candidate). Final packages must therefore be rebuilt from the integration
commit after all workers land; the numbers below verify the mechanism at HEAD.

Each profile was built twice from `2e9287e` and compared byte-for-byte
(`cmp` clean), clean-installed to a fresh directory, and checked with
`doctor`, first-run `tools/gles.py route G04` + `doctor` (engineering/lab;
core has no CLI by design), and a post-run `check`:

| Profile | Files | Archive bytes | Source (uncompressed) bytes | Budget | SHA-256 (HEAD build) |
| --- | ---: | ---: | ---: | ---: | --- |
| core | 138 | 1,010,608 | 960,428 | 2 MiB | `acadd2732acc5bfd10757219192a1a2191032e096eb4a8117768f6f3082bc355` |
| engineering | 231 | 1,573,525 | 1,490,811 | 6 MiB | `cfa74ad81d776fb24d7952cd0f7c338f940a6504ae14d05fdb28bae695e4300f` |
| lab | 2,061 | 25,247,576 | 24,541,242 | none | `96d3f1cf0428e4ffd8ff575d0b5ddcd800660da9c14388784c36faa0777d0999` |

Core and engineering are within budget on both archive and uncompressed
source bytes. Doctor reports `PROFILE_CHECKED` for all three (123 documents,
23 route refs checked; dependency closure is computed at build time by
`package_profiles.dependency_contract` and re-verified against the installed
tree). Route G04 and `gles.py doctor` exit 0 from the installed engineering
and lab trees. `software_first_run` reports `BLOCKED` in this VM because no
EGL/GLESv2 shared libraries are present (`find_library` returns `None`); the
Mesa first-run itself was not executed here and remains covered only by CI's
`validation.yml` step on the integration commit.

Upgrade/rollback/tamper, exercised on real archives: core@`1532ab2` installed
to directory A, core@`2e9287e` installed to directory B (upgrade), B doctor
passes at `2e9287e`, A doctor still passes at `1532ab2` (rollback = re-check
the untouched earlier directory), installing B over A is refused, and
appending one byte to an installed `SKILL.md` makes both `doctor` and `check`
fail with a size/hash mismatch.

Gap fixed: profile budgets were recorded but never enforced.
`dependency_contract` now raises when source bytes exceed the profile budget,
and `package_skill.identity` (install/check/doctor) rejects a manifest whose
budget differs from the canonical budget or whose source bytes exceed it, so
a package cannot widen its own budget. Because the distribution manifest
embeds the `package_profiles.py` policy hash, archive hashes change with this
fix (core rebuilt twice, deterministic, SHA-256
`c521bd4fa62af56bcac8d54c7fb57b2a9724d748b6f790b491044170304b2d86`); all three
profiles must be rebuilt from the integration commit regardless.

Windows/WSL: not run (no Windows host available). Code review only:
`path_for` rejects reserved device names (CON/PRN/AUX/NUL/COM1-9/LPT1-9),
trailing dots/spaces, `\\:*?"<>|` and control characters, and casefold
duplicates are rejected at build and install, so drive/UNC/backslash archive
paths cannot be expressed; `installed_inventory` refuses symlinks and
reparse points (`st_file_attributes & FILE_ATTRIBUTE_REPARSE_POINT`); doctor
reports the Mesa software first-run as `BLOCKED` off Linux. Unverified on
Windows: long-path (>260 chars) installs (no `\\?\` prefix handling),
case-insensitive filesystem behaviour beyond the casefold checks, and CRLF
handling of installed text files. WSL is expected to follow the Linux path
but was not run.

## Metrics: actual numbers from repo data

| Metric | Target | Actual (defined) | Actual (evidence-graded) | Status | Source |
| --- | ---: | ---: | ---: | --- | --- |
| Knowledge cards | 31 | 31 | 31 listed in index README | PASS (defined) | `references/cards/[0-9][0-9]-*.md` |
| Strategies | 6 | 6 | 0 physical receipts | PASS defined / BLOCKED physical | `references/skill-index.json` `strategy_ids`; `references/decision/v111-strategies.json` |
| Decision scenarios | >=20 | 27 synthetic advisor cases (1 recommended, 1 quality-rejected, 25 insufficient-evidence) | 0 business scenarios | BLOCKED | `benchmarks/optimization_advisor/cases.json` (all `synthetic-contract-test`) |
| Positive/negative composite scenarios | >=20 | 0 (no composite registry in repo) | 0 | FAILED | searched `tools/`, `benchmarks/`, `references/`, `docs/`; advisor cases are single-factor |
| Quality/performance tradeoffs | >=12 | 0 business tradeoffs (proxies not counted: 13 synthetic `gpu_cost` cases, 60 synthetic quality-policy samples) | 0 | BLOCKED | `benchmarks/gpu_cost/cases.json`, `benchmarks/quality_policy/fixture.json` (`synthetic_fixture`) |
| Replayable A/B protocols | >=30 | 24 (16 shader A/B cases + 2 optimization-pair families x 4 inputs) | 0 physical | FAILED (<30) | `benchmarks/shader_ab/cases.json`, `benchmarks/shader_ab/optimization_pairs.py` |
| Negative controls | >=10 | 24 (16 shader counterexamples + 8 negative arms) | software only | PASS defined / BLOCKED physical | same as above |
| Unique experience cases | >=50 | 3 in-repo + 2 engine logical cases (external DB) | 2 approved reproduced-software | FAILED | `references/experience/v111-cases.json`; `docs/v1.1.5/execution-status.md` (2 CANDIDATE) |
| Conflicts / counterexamples | >=10 | 1 experience counterexample | 1 | FAILED | `references/experience/v111-cases.json` (`fetch-mesa-crash`) |
| Physical GPU classes | >=2 | 5 families listed, all `NOT_RUN`, captures empty | 0 | BLOCKED | `benchmarks/device_portability/matrix.json` |
| Native GLES engines | 4 | 4 routes (G02/G03/G06/G07) | 2 with any run (Godot host-software, Filament emulator); Cocos/Unity 0; physical 0 | BLOCKED | `references/skill-index.json`; `docs/v1.1.5/engine-business.md` |
| Business lines | 8 | 8 routes G01-G08 | 0 closed | PASS defined / OPEN | `references/skill-index.json` `scenarios` |
| Work orders | 20 | 20 routes B01-B20 | 0 per-order accepted | PASS defined / OPEN | `references/skill-index.json` `work_orders` |
| Complete failure/fallback paths | >=2 | fence-ring 7 fault kinds with fallback receipts + G04 cache/bad-asset fallback | software scope only; business/physical 0 | PASS software / BLOCKED physical | `tools/validate_closure_receipt.py` `FENCE`; `docs/v1.1.5/execution-status.md` |
| Frozen agent corpus | 100 | 100 cases, freeze hashes present | 0 provider responses | PASS corpus / BLOCKED eval | `benchmarks/agent/final-eval/cases.json`, `freeze.json` (independent review `NOT_RUN`, heldout not certified) |
| Flagship tasks | >=40 | 0 defined in repo | 0 | FAILED | only the target constant in `tools/check_v112_baseline.py` |
| Project-loop tasks | >=25 | 0 defined in repo | 0 | FAILED | no source found |
| Agent evaluation | real responses | preflight only | `BLOCKED_BY_PROVIDER`, adjudicated responses 0 | BLOCKED | `benchmarks/agent/final-eval/evidence/summary.json`; `tools/check_v115_agent_preflight.py` |
| Historical obligations retained | 25/146/60/11 | 25 sources / 146 / 60 / 11 | 0 closed by signed bundle in repo | PASS retained / OPEN | `tools/check_v114_acceptance.py obligations()` |

No number above was rounded up from a proxy: synthetic fixtures are labelled
synthetic, and gaps are reported as FAILED/BLOCKED rather than filled.

## Research radar chain

| Stage | Wiring found | State |
| --- | --- | --- |
| Discovery | `references/research/update_radar.py` + scheduled `.github/workflows/research-radar.yml` (weekly/monthly, restores prior history artifact); `tools/check_radar_lineage.py` audits two adjacent runs from trusted ZIP hashes | works; lineage audit needs the external artifact ZIPs + pins file, not in repo |
| Review | `validate_decision` stages candidate/source_verified/reproduced/accepted/rejected/deferred; report carries `review_decisions` | validator exists, but the workflow never supplies decisions: historical runs have 0 review decisions (`docs/v1.1.5/remaining-acceptance.md`) |
| Reproduce | `docs/v1.0.9/research/experiment-chain.json` binds 4 reviewed signals to bounded controls; `tools/check_v109_research_chain.py` re-hashes review + experiment/test files | PASS (4 links); 3 bounded controls, 1 no local experiment; explicitly not exact-upstream, independent review `NOT_RUN`, rule promotion `NONE` |
| Adopt / reject | `accepted` requires rule_ids, device_conditions, minimal_sample, test_ids, affected_sections, reviewer; `rejected` stage exists | 0 accepted, 0 rejected on record; no code path turns an accepted decision into a rule/card change |
| Experience | no import path from radar decisions into `tools/experience_cases.py` | GAP: adopted/rejected signals cannot become experience cases automatically |
| Retire | window identity expiry in lineage audit; experience `retract` exists separately | GAP: no retired/withdrawn radar stage and no link from radar withdrawal to experience retraction or rule removal |

Radar tests run: `tools/test_v109_research_chain.py`,
`test_v109_research_index.py`, `test_v109_research_review.py`,
`test_v109_radar_window.py` (23 tests OK) and
`references/research/test_radar_history.py`, `test_update_radar.py`,
`test_v104_radar.py`, `test_v105_radar.py`, `test_v107_radar.py` (36 tests
OK); `check_v109_research_chain.py` prints PASS with 4 links. The gaps above
are outside this worker's owned files and are reported, not fixed here.

## External resources still required (exact)

- Physical GPU gate: >=2 physical GPU classes (e.g. Adreno and Mali devices,
  PowerVR where historical obligations apply) with installable debug builds,
  vendor timing/counter tools, an attributable power rail or power meter, an
  HDR panel with a trusted signal source and calibrator, and >=1800s runs per
  class covering all six strategies.
- Engine gate: Cocos Editor/native Android export template with licensed
  storefront assets; Unity Editor with pinned URP/Android SDK and an approved
  project; representative Godot/Filament business assets (skinned/LOD models,
  real glTF/IBL, licensed fonts for G08); target devices for native runs.
- Provider gate: a real model provider account with budget, frozen
  flagship/project-loop task sets (>=40/>=25, currently undefined in repo),
  project inputs, and an independent pre-reviewer and scorer.
- Historical gate: the v1.1.2 enhancement task book original, original
  artifacts for the 217 retained ids, an independent reviewer and trusted
  public keys maintained outside the evidence bundles.
- Experience/decision gates: real workloads with reproducible capture and
  quality oracles on target drivers to grow 2 approved cases to >=50 unique
  cases, >=10 conflicts, >=20 composite scenarios and >=12 tradeoffs.
- Final CI gate: a full `validation.yml` run on the final integration
  commit/tree (including the Mesa first-run this VM cannot execute), then
  rebuilt core/engineering/lab packages from that commit.
- Windows/WSL profile verification: a Windows host (and WSL distro) to run
  install/doctor/route and the long-path and case-insensitivity checks.
