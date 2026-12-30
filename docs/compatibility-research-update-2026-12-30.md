# iOS 15/16 compatibility research update — 2026-12-30

## Scope and evidence boundaries

This update records static binary-analysis work on the pinned ChatGPT 1.2026.342 IPA. It does not claim that a modified IPA has been produced or tested on an iOS 15 or iOS 16.2 device.

## Completed workflow evidence

- Startup trace Run #120: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52495344902 — passed.
- Missing-framework import audit Run #175: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52495344901 — passed.
- Static repository checks Run #557: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52495344904 — passed.
- Static repository checks Run #558: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52649975640 — passed.
- Static repository checks Run #560: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52650050511 — passed.
- Follow-up full missing-framework audit Run #178: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52650050589 — running when this report was written.

The pinned IPA was downloaded and hash-verified in the completed analysis workflows, then removed from the runner after analysis.

## Startup initializer inventory

Run #120 resolved and disassembled all 33 startup initializer entries:

| Image | Initializers | Disassembled | Direct BL | Indirect BLR |
|---|---:|---:|---:|---:|
| Main executable | 0 | 0 | 0 | 0 |
| ChatGPT.framework | 7 | 7 | 14 | 1 |
| OpenAIXPlat.framework | 26 | 26 | 89 | 26 |
| **Total** | **33** | **33** | **103** | **27** |

No initializer entry remained unresolved in that run.

The BLR parser now retains a 24-instruction look-back window and records all visible definitions of the branch-target register in that window. In the 27 initializer BLR sites, the longest actual preceding context in the disassembly was 13 instructions; shorter functions naturally have fewer preceding instructions. A synthetic regression test with more than 24 preceding instructions verifies that the parser retains exactly the latest 24.

## Framework import evidence

Run #120's import-strength report recorded the following examples:

- Main executable AppIntents: 312 strong import records / 45 weak; 315 strong bind sites / 45 weak.
- ChatGPT.framework AppIntents: 7 strong / 0 weak.
- ChatGPT.framework ActivityKit: 67 strong / 1 weak; 95 strong bind sites / 1 weak.
- ChatGPT.framework FinanceKit: 14 strong / 9 weak; 14 strong bind sites / 9 weak.
- ChatGPT.framework MarketplaceKit: 8 strong / 0 weak.
- ChatGPT.framework libswiftObservation: 9 strong import records / 0 weak; 207 strong bind sites / 0 weak.
- OpenAIXPlat.framework libswiftObservation: 8 strong / 0 weak; 8 strong bind sites / 0 weak.

Strong import records and bind-site counts are different measures. Weak FinanceKit imports do not cancel the independent strong FinanceKit imports. A bind-site count is not a count of reachable runtime API calls.

## Indirect-call and framework correlation evidence

Run #175's selected-function correlation found:

- Main executable function 0x100056c60: one missing-framework bind xref and 90 indirect branch sites; the site classifier reported 39 compiler stack-check sites, 6 object-field loads, and 45 unresolved indirect targets.
- Four selected framework functions: two contained indirect sites, with six total sites classified as object-field loads.
- The callback-pair scanner recorded 17 pair observations and two cross-function pair correlations. The repeated x22-based pairs (x8,x20) are useful object/context-flow leads, but do not prove the runtime identity or use of the stored values.
- The raw-pointer candidate scan found one aligned 4-byte byte-pattern match for one selected function address. This is only a raw candidate and not proof of a function pointer.

Function-level xref correlation does not prove that an indirect branch invokes the imported framework symbol. Runtime reachability, Swift metadata dispatch, and control-flow joins remain unresolved.

## New conservative base-register provenance analysis

The indirect-branch analyzer now adds `base_register_origin` for object-field loads. It follows a bounded same-function chain of simple register aliases, address materialization, arithmetic derivations, and memory loads. It stops when a direct or indirect call may clobber a caller-saved register. It deliberately labels inherited values, loads, and unresolved chains as provenance evidence rather than resolved object identities.

The test suite covers:
- a callee-saved register restored from a stack slot;
- the stack-pointer origin and slot offset;
- stopping a caller-saved register trace at a preceding direct call.

Code commits:
- `beae4413b816e7c25e690b1b18e92626be20fa01` — add base-register provenance tracing.
- `edbce314d43b2b98cf13c3e6caf18b2e58e1c498` — add provenance regression tests.
- `8f18cb84244e8d8ddf48676f82489823b5cf06f0` — include direct BL in caller-saved clobber boundaries.

Run #560 passed static repository checks. Run #178's full IPA audit was still running at report time.

## Compatibility status

| Milestone | Status |
|---|---|
| Pinned IPA hash verification and sanitized static analysis | Complete |
| 33/33 initializer resolution and disassembly | Complete |
| Direct BL stub attribution and import-strength inventory | Complete |
| 24-instruction BLR context capture and regression coverage | Complete |
| Conservative base-register provenance implementation | Implemented; full IPA audit pending |
| Full Swift/Objective-C dynamic dispatch reachability | Incomplete |
| Image-by-image ABI-safe dependency disposition | Incomplete |
| ABI-safe compatibility patch | Not started |
| Modified IPA build/signing | Not started |
| iOS 15 device install, cold launch, and feature validation | Not performed |
| iOS 16.2 device install, cold launch, and feature validation | Not performed |

**Device-verified compatibility remains 0% for iOS 15 and 0% for iOS 16.2.** Static analysis progress must not be presented as device compatibility.


## Follow-up callback-layout candidate analysis

A further conservative pass was added to `scripts/audit_callback_pair_flow.py`:

- The existing strict cross-function correlation still requires the same base-register name, field offset, and register pair.
- A separate offset-only pass now reports store/load pairs that share a field offset and pair width even when register allocation differs.
- These weaker matches are explicitly labelled `offset_only_layout_candidate_not_identity`; they do not establish a shared object instance, common field type, or callback/context meaning.
- The output includes the producer and consumer function-address sets and explicit limitations.

Regression coverage includes a store through `x22` and a load through `x24` at the same offset. The test verifies that this becomes only an offset-layout candidate, not a strict cross-function correlation.

Commits:
- `01b10b10b59258eb0595229087018dd72a84e730` — add register-agnostic layout candidates.
- `4745228e951181bf8680cbb5539b0f6bdd377e24` — add regression test.

Static repository checks for the analysis change passed: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52656786633

Full IPA audit runs for the new analyzer and preceding provenance changes were still running at the time of this update:
- https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52656786684
- https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52656803787

No IPA compatibility patch, signing, or device validation is claimed.
