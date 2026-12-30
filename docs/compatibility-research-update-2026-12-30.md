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


## Verified follow-up audit results — 2026-12-30

The previously pending full-IPA jobs have now completed successfully:

- Base-register provenance audit Run #179: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52655010166 — passed.
- Follow-up provenance audit Run #180: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52655014756 — passed.
- Callback-layout audit Run #181: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52656786684 — passed.
- Callback-layout audit Run #182: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52656803787 — passed.
- Latest static repository checks Run #566: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52656854519 — passed.

Run #182's address-level artifact (artifact ID `18203290168`) was inspected. The callback-pair output contains 17 pair observations, two strict cross-function correlations, and two offset-layout candidates. The two offset candidates are at `0x198` and `0x1a8`; each records a store in function `0x78eda2c` and a load in function `0x78edf5c`. Both the store and corresponding load are immediately followed by an indirect call through `x8`. Both bases are `x22`, and the bounded same-function scan classifies the base as inherited at function entry.

This is a stronger, concrete callback/context-flow lead than an offset-only match across unrelated register names: the two functions reuse the same base register, pair registers, offsets, and adjacent indirect-call pattern. It still does **not** prove that the two functions operate on the same object instance, that the stored pair is a callback/context pair, or that either indirect call reaches an unavailable framework API. The ABI and caller data-flow into `x22` remain to be resolved.

The main executable xref artifact continues to show one AppIntents bind xref in function `0x100056c60` and 90 indirect branch sites in that function. Its single bind xref is to `_$s10AppIntents0A19ShortcutPhraseTokenO15applicationNameyA2CmFWC`; proximity alone is not evidence that any of the 90 indirect branches calls that symbol. The four selected framework functions contain six object-field indirect sites, including the two callback-pair sites described above.

The earlier “full IPA audit pending” statements above describe the state when that section was first written. They are superseded by the completed Run #179–#182 results recorded here.

## Updated compatibility status

| Milestone | Status |
|---|---|
| Static tests for base-register provenance and callback-layout analysis | Passed |
| Full pinned-IPA audit for base-register provenance | Passed (Runs #179–#180) |
| Full pinned-IPA audit for callback-layout candidates | Passed (Runs #181–#182) |
| Two callback/context field-layout leads identified for further tracing | Identified; runtime identity unresolved |
| Full Swift/Objective-C dynamic dispatch reachability | Incomplete |
| Per-image ABI-safe dependency disposition | Incomplete |
| ABI-safe compatibility patch | Not started |
| Modified IPA build/signing | Not started |
| iOS 15 device install, cold launch, and feature validation | Not performed |
| iOS 16.2 device install, cold launch, and feature validation | Not performed |

**Device-verified compatibility remains iOS 15: 0%; iOS 16.2: 0%.** No compatibility percentage is increased based on static analysis or CI-only success.


## FinanceKit caller-edge correlation from Run #182

A second pass over the same Run #182 artifact correlated the two callback-flow functions with direct caller records for FinanceKit-referenced function targets:

- Function `0x78eda2c` is listed as a direct caller of `0x78ee8b8` and `0x78ff0ec`.
- Function `0x78edf5c` is listed as a direct caller of `0x78ee090` and `0x78ff0ec`.
- The referenced target functions carry FinanceKit symbol xrefs:
  - `0x78ee8b8`: `_$s10FinanceKit0A5StoreC8DataTypeO09financialD0yA2EmFWC`
  - `0x78ff0ec`: `_$s10FinanceKit0A5StoreC8DataTypeO09financialD0yA2EmFWC`
  - `0x78ee090`: `_$s10FinanceKit0A5StoreC15UpdateFrequencyO6hourlyyA2EmFWC` and several `BackgroundDataType` case constructors (`transactions`, `accountBalances`, `accounts`).

This caller-edge evidence materially narrows the lead: the two functions with the paired field stores/loads also have direct calls to functions whose code contains FinanceKit symbol references. This is stronger than proximity between an indirect branch and an import slot. It still does not establish that the call path is startup-reachable, that the indirect callback target itself is a FinanceKit API, or that the functions are executed on every launch. The static caller records and symbol xrefs are evidence of code-level dependency, not runtime execution.

The next analysis target is to trace callers and control-flow predecessors into `0x78eda2c` and `0x78edf5c`, determine whether the FinanceKit-referencing functions are guarded by availability checks or feature gates, and map those guards to the missing-framework strong imports. No compatibility patch is justified until this path and its ABI boundary are understood.


## Conditional-branch target indexing — verified full-IPA follow-up

The callback-pair analyzer now records nearby conditional branch instructions around each relay/dispatch call and resolves branch destinations to instruction indices when the destination is present in the selected function's disassembly window. This is deliberately bounded evidence, not a complete control-flow graph.

The full IPA audit on commit `67eda29a56657b3f1033584bab2ca20cb8657d8d` completed successfully:

- Static validation Run: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52664499928 — passed.
- Full missing-framework / callback-flow audit Run: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52664500020 — passed.
- Address-level artifact: `release-v1-symbol-xref-caller-audit`, artifact ID `18204909394`.

The resulting callback-flow artifact reports:
- 17 callback-pair observations;
- 2 producer relay sequences;
- 3 consumer dispatch sequences;
- 2 cross-function relay/dispatch shape matches;
- 2 matched field offsets: `0x198` and `0x1a8`.

For the two producer sequences in function `0x78eda2c`, nearby conditional branches target instruction indices at or after the indirect call site. In the consumer function `0x78edf5c`, the `0x198` dispatch has a preceding conditional branch whose target resolves before the call, while the `0x1a8` dispatch has preceding branches targeting at or after the call. These observations nominate distinct control-flow regions for further analysis; they do not establish whether the call is taken, whether the branch condition is true at runtime, or whether the producer and consumer share an object instance.

The branch-target indexer has explicit regression coverage for resolving destinations before and after a call. It does not yet build basic blocks, resolve all unconditional/indirect branches, compute dominance, or prove call reachability. The next static-analysis step is to build a bounded per-function control-flow graph and trace the x22 entry value through caller/callee boundaries, rather than infer callback identity from matching offsets.

**Compatibility status is unchanged:** no ABI-safe patch has been made, no modified IPA has been installed, and no iOS 15 / iOS 16.2 device validation has been performed. Device-verified compatibility remains iOS 15: 0%; iOS 16.2: 0%.


## CFG branch-to-callback control mapping — full IPA verified

The callback-flow analyzer now maps each conditional basic-block terminator to its successor paths and checks whether those paths can reach a selected callback call block. A conditional branch is reported as controlling a call only when one successor can reach the call block and another cannot, within the bounded CFG. This is path evidence, not proof that the branch condition has a particular runtime value.

Implementation commits:
- `8a1f0af58a78413f1647e66c4412c44ed89f47fc` — add conditional CFG branch-to-dispatch mapping.
- `27326366337c9eb61638e0ee88dba33fa2f0620e` — add regression test for a conditional branch that skips a callback dispatch.

Validation:
- Static checks Run #585: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52672244002 — passed.
- Full IPA audit Run #197: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52672243971 — passed.
- Static checks Run #586: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52672260384 — passed.
- Full IPA audit Run #198: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52672260422 — passed.
- Run #198 address-level artifact: `release-v1-symbol-xref-caller-audit`, artifact ID `18208436760`.

Run #198's callback-flow artifact retains 17 pair observations, two producer relay sequences, three consumer dispatch sequences, and two cross-function relay/dispatch shape matches. The new CFG mapping yields the following concrete observations:

- In producer function `0x78eda2c`, the first callback relay call at `0x78edbcc` is gated in the bounded CFG by a chain of conditional blocks beginning at `0x78edb8c`. The path includes checks at `0x78edb90`, `0x78edba4`, `0x78edbb4`, and `0x78edbc0`; each has an alternate successor that cannot reach that callback block within this CFG.
- The second producer callback at `0x78edbdc` is additionally preceded by the conditional at `0x78edbd0`, whose alternate successor skips that second call.
- In consumer function `0x78edf5c`, the dispatch at `0x78edf98` is controlled by the initial `tbz` at `0x78edf80`. The dispatch at `0x78edfac` is in a later gated region, with conditional branches at `0x78edf9c` and `0x78edfa4` controlling entry into the call block. The subsequent dispatch at `0x78edfb8` is additionally gated by `0x78edfb0`.

This materially narrows the investigation: the paired callback paths are not unconditional straight-line operations. However, the current analysis does not yet resolve the semantic meaning of the tested bits/registers (for example, feature state, object validity, or OS availability), nor does it trace those values to their producers across all callers. The branch targets and reachability are limited to the selected function windows; unresolved external or indirect control flow remains a limitation. It would be unsafe to label these checks as iOS availability guards without further evidence.

## Compatibility status after Run #198

| Milestone | Status |
|---|---|
| Conditional branch-to-callback path mapping | Implemented; static checks and full IPA audit passed |
| Callback relay/dispatch control-flow gates | Identified in producer and consumer functions; condition semantics unresolved |
| Cross-function identity of the x22 context/object | Unresolved |
| FinanceKit-related caller/target semantics and availability guard mapping | Incomplete |
| Complete Swift/Objective-C dynamic dispatch reachability | Incomplete |
| ABI-safe handling of missing frameworks and Swift runtime metadata | Incomplete |
| Compatibility patch / modified IPA | Not produced |
| iOS 15 and iOS 16.2 device installation and feature validation | Not performed |

**Device-verified compatibility remains iOS 15: 0%; iOS 16.2: 0%.** These audit passes establish repeatable static-analysis evidence only; they do not establish launch compatibility.
