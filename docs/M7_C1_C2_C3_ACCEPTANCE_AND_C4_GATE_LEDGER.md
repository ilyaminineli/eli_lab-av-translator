# M7 C1–C3 Acceptance Ledger and C4 Production Gate

**Status date:** 7 December 2026  
**Authority:** This is the current dependency-gate status record for the isolated M7 work branches. It records evidence and open decisions; it is not itself an owner approval.

## Executive decision

**M7-C4 production integration gate: CLOSED. Do not start production integration or connect the detached C4 prototype to the live application.**

The C1, C2 and C3 Windows software-quality reruns are green. They do not complete the remaining physical, live-performance, artist-review or owner-approval requirements. No owner sign-off is recorded below. The gate must remain closed until the required records exist and have been reviewed.

## Verified branch and CI evidence

| Workstream | Branch                                         | Exact code revision tested                 | Windows Quality evidence                                                                           | Software result                                           | External acceptance                                                                                  |
| ---------- | ---------------------------------------------- | ------------------------------------------ | -------------------------------------------------------------------------------------------------- | --------------------------------------------------------- | ---------------------------------------------------------------------------------------------------- |
| C1         | `feature/m7-c1-motif-grammar-visual-memory`    | `12a98e1bee4c71cabcb80ff91f6e9cf1b6dfa5cc` | [Run #47807462965](https://github.com/ilyaminineli/eli_lab-av-translator/actions/runs/47807462965) | Compile, Ruff, 113 tests, Japanese typography proof: pass | Target GPU/projector, long-session and venue review not run; owner sign-off pending                  |
| C2         | `feature/m7-c2-perceptual-orchestration`       | `5c7c4ceb4b91f68a8ea7ed67cb10e8f24176ae07` | [Run #47808358768](https://github.com/ilyaminineli/eli_lab-av-translator/actions/runs/47808358768) | Compile, Ruff, 142 tests, Japanese typography proof: pass | Output-owned frame capture adapter and production/artist review not complete; owner sign-off pending |
| C3         | `m7-c3-music-intelligence-visual-score-inputs` | `7a61e03fe41fba6caa99ea87c989515cac711942` | [Run #47807914676](https://github.com/ilyaminineli/eli_lab-av-translator/actions/runs/47807914676) | Compile, Ruff, 153 tests, Japanese typography proof: pass | Full live SONATA rehearsal and raw OSC evidence not produced; owner sign-off pending                 |

The follow-up commits that update the C1/C2/C3 documentation do not change the tested runtime code. The SHAs above identify the exact C1/C2/C3 heads used by their final Windows runs.

## Required acceptance still open

### C1 — target hardware, projector and venue

**State: OPEN — software CI pass only.**

The current C1 target-hardware runbook records the Windows baseline and defines the physical test protocol. The following have not been evidenced:

- Target GPU, driver and OpenGL renderer/capabilities report.
- Actual projector path, display modes and output signal-chain verification.
- Independent preview/projector GPU resource and output verification.
- Projected Anchor / FragmentField audition and restoration review.
- Proposed 90-minute target-hardware stability run with telemetry.
- Venue-specific photosensitivity, perceived-motion and audience-distance review.
- Complete evidence manifest and hardware/runtime/venue/C1 sign-offs.

The environment used for this ledger has no access to the target Windows GPU, connected projector or venue. No physical pass is inferred from CI.

### C2 — perceptual output evidence

**State: OPEN — contract/software baseline implemented; production capture acceptance pending.**

The C2 branch contains the perceptual context/target contracts, independent metric vectors and bounded CPU RGBA raster sampler. The sampler consumes an already-copied composited frame; it does not capture the live preview/projector output. The output-owned capture adapter, frame/resource budget evidence, real output comparisons and artist/owner review remain open.

### C3 — actual SONATA rehearsal

**State: OPEN — source bridge and synthetic fixture verified; live rehearsal not run.**

The companion producer repository is `ilyaminineli/sonicpi_eli_lab`:

- Producer branch: `feature/m7-c3-sonata-semantic-events`.
- Code-bearing patch revision: `6c3d9883fd24ddf229b5bb932dc1a520c44c55b9`.
- Companion branch documentation head: `0d2319d259dee40ee2581ded12ac3bf8ea16d9c6`; this is a guide-only follow-up. The patch file blob remains `f8d20278d6fc1871bb9788bc9e3940cb6f0c8e1a`.
- Patch: `04_LIVE/SEULPIRLEAMBACY/SONATA_expanded.rb`.
- Arrangement: 92 BPM, 4/4, 384 bars, approximately 16 minutes 42 seconds.
- Expected authored semantic trace: 16 `section_enter` events and 95 `phrase_enter` events at bars 4 through 380.

Those counts are expected source behaviour, not observed live packets. The checked-in AVTranslator trace fixture is synthetic. No full Sonic Pi performance, raw OSC trace or live transport-probe evidence is recorded.

The actual rehearsal requires Sonic Pi to run the companion patch while a C3-enabled AVTranslator instance receives OSC at the configured endpoint (default `127.0.0.1:57121`). The execution environment used for this ledger has no Sonic Pi executable or access to the target host/audio setup. Therefore the live performance has not been represented as completed.

The rehearsal evidence must include the unmodified raw OSC capture and decoded trace, session/sequence integrity, bar order, semantic event counts and payloads, legacy-route continuity, terminal stop behaviour, plus separate tempo-change, pause/resume, rewind/replay, duplicate and stale/out-of-order probes.

## Owner sign-off register

A green workflow is not a signature. Do not fill a signer name or approval date on behalf of another person.

| Acceptance area                                           | Required owner/reviewer                    | Required evidence                                                                                                    | State                     | Signer / date / decision |
| --------------------------------------------------------- | ------------------------------------------ | -------------------------------------------------------------------------------------------------------------------- | ------------------------- | ------------------------ |
| C1 motif ontology, lineage operations and artist workflow | C1 owner                                   | C1.6/C1.7 reviewed at the tested revision, deterministic/lock/rollback evidence and artist workflow acceptance       | Pending                   | Not recorded             |
| C1 target GPU, projector and runtime                      | Hardware operator and runtime/output owner | Completed target-hardware manifest, GPU/GL report, output separation, long-session telemetry and resolved failures   | Pending                   | Not recorded             |
| C1 venue safety                                           | Venue/safety reviewer                      | Venue-specific motion/photosensitivity review, restrictions and configuration sign-off                               | Pending                   | Not recorded             |
| C2 metric validity and target authoring                   | C2 owner / artist reviewer                 | Metric units, method, confidence/freshness and target profile review; output-owned sampling integration and evidence | Pending                   | Not recorded             |
| C3 source/time/replay/mapping semantics                   | C3 owner                                   | Current C3 contract review and accepted event/observation/mapping/score semantics                                    | Pending                   | Not recorded             |
| C3 actual producer rehearsal                              | Music/producer owner and runtime operator  | Full 384-bar Sonic Pi rehearsal, raw OSC capture, decoded timeline evidence and transport probes                     | Pending                   | Not recorded             |
| Composition transaction, undo and persistence boundary    | Existing C0/C1 mutation-boundary owner     | Accepted atomic-commit/undo/persistence and recovery evidence                                                        | Pending                   | Not recorded             |
| C4 architecture and determinism                           | C4 technical reviewer                      | Review against the formally accepted C1/C2/C3 revisions and the C4 rehearsal evidence bundle                         | Blocked by upstream gates | Not recorded             |

No branch-specific pull requests or review records were found for the inspected C1, C2, C3 or C4 branches. This ledger therefore records no GitHub review-based owner approval.

## C4 gate reopening conditions

Reopen the C4 production gate only after all of the following are true and linked from this ledger:

1. C1 target hardware/projector evidence is complete; venue review is approved; C1 workflow and artist-facing operations are explicitly accepted by the C1 owner.
2. C2 output-owned sampling is integrated through the existing output owner, real output evidence/resource budgets are reviewed, and the C2 metric/target contract is explicitly accepted by its owner and artist reviewer.
3. C3 has a raw capture from an actual full SONATA run against the C3-enabled AVTranslator receiver; event ordering/counts and every required transport/error probe are verified; the C3 source/time/replay/mapping contract is explicitly accepted by its owner.
4. The transaction/undo/persistence boundary owner and runtime/output/safety owner sign the relevant safety and recovery contracts.
5. The C4 technical reviewer confirms the exact accepted dependency SHAs, reproducibility, and the complete evidence bundle. All required signers and dates are recorded above.

When these conditions are satisfied, update this ledger with the evidence links, accepted SHAs, signer names, dates and explicit decisions. Only then may the C4 acceptance rehearsal move from its current pre-implementation plan to a controlled production-integration gate review.

**Current decision remains: C4 production integration is not authorized.** Keep the existing detached C4 prototype disconnected and do not merge or promote it.
