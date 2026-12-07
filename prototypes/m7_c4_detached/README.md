# M7-C4 detached planning prototype

**Prototype only. Not production code. Not connected to AVTranslator.**

This package is an isolated experiment to exercise candidate planning and state transitions before C1, C2 and C3 are accepted.

## Run

From this directory:

```bash
python -m pytest -q
```

Requires Python 3.10+ and pytest. The implementation itself uses only the Python standard library.

## What it demonstrates

- immutable CPU-only planning snapshots and authored VisualIntent;
- a complete provisional seven-context schema for musical, audio observation, visual composition, perceptual, artist intent, runtime and bounded VisualMemoryContext references;
- stable VisualObject/Layer pairing, motif/gesture/pattern/lineage references, explicit confidence/freshness and safety/runtime limits;
- stable SHA-256 seed derivation, per-target reproducible PRNG streams and bounded deterministic candidate generation;
- explicit `hold` candidate, including manual mode, weak-confidence and already-satisfied-target cases;
- validation before candidate evaluation, including resource budgets as hard gates;
- multi-dimensional score vector and per-candidate evidence, deliberately not a universal scalar quality score;
- versioned evaluator provenance carried into decisions and memory records;
- proposal, preview, accept, reject, commit, expire and undo transitions;
- commit-time revision, lock and manual-override rechecks;
- validation of every target before any sandbox write;
- undo conflict protection, replay fingerprints, decision provenance and complete intent/mode snapshot fingerprints and bounded snapshot/candidate sizes;
- synthetic Anchor / FragmentField phrase-return proposal, breakdown subtraction and weak-evidence hold scenarios;
- event-trigger classification for authored music, composition, performer, perceptual and safety changes, while explicitly ignoring raw audio/render frames and requiring Application-owned planning ticks;
- planning-failure/purity guard that returns a structured retain-last-valid-composition fallback.

## Current test result

**98 focused prototype tests passed locally** on 7 December 2026, with `compileall` successful. This is a unit-test result for the detached sandbox only. It is not an AVTranslator integration test, a Windows Quality run, or C1/C2/C3 acceptance evidence. Ruff was not available in the local prototype environment.

## Deliberate limitations

- This does **not** import `core.application`, `Composition`, `Layer`, `VisualMutationAdapter`, rendering code or runtime services.
- It uses a synthetic scalar `activity` field and illustrative heuristics. These are not accepted C2 PerceptualEstimate metrics or C3 music semantics.
- The Anchor / FragmentField tests are proposal-level scenarios, not actual motif creation, phrase-event handling or rendering.
- It does not implement production snapshot adapters, persistent memory, UI, runtime scheduling, safety profile integration or actual rendering.
- Its sandbox transaction demonstrates the desired atomic semantics; it does not prove that the current production mutation boundary can commit arbitrary multi-object edits atomically.
- Candidate scores currently use an authored fixed lexicographic priority. This is a design probe, not an accepted ranking policy.

Do not import this prototype into production. Keep the C4 implementation gate closed until C1.6/C1.7, C2 and C3 contracts and acceptance evidence are recorded.
