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



## Full-IPA FinanceKit xref/caller correlation and extended branch provenance — 2026-12-30

Run #203 completed successfully on commit \`13eef363bcd9d5dbe5510ac8f957919d9292e539\`:

- Full missing-framework symbol audit: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52675376844 — passed.
- Static repository checks: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52675376783 — passed.
- Address-level artifact: \`release-v1-symbol-xref-caller-audit\`, artifact ID \`18209243316\`.

The artifact reports 76 framework-level xref observations across 33 referenced slots:
- ActivityKit: 55 references / 16 slots.
- FinanceKit: 13 references / 10 slots.
- MarketplaceKit: 6 references / 6 slots.
- libswiftObservation: 2 references / 1 slot.
- Main executable AppIntents: 99 references / 49 slots.

The caller correlation covers 45 xref functions, matches all 45 caller records, and identifies 36 direct-call edges across 18 functions. This is static correlation; reference counts are not counts of unique runtime API invocations.

The FinanceKit paths are now more specific:
- In \`0x78eda2c\`, \`bl 0x78ee8b8\` at \`0x78edb88\` is followed by \`tbz w0, #0, 0x78edc38\` at \`0x78edb8c\`. The target \`0x78ee8b8\` has a FinanceKit xref for \`FinanceKit.Store.DataType.financial\`; direct caller records list \`0x78eda2c\` and \`0x78edccc\`.
- Function \`0x78edccc\` independently calls \`0x78ee8b8\` at \`0x78edce0\`, followed by a test of the returned \`w0\` bit at \`0x78edce4\`.
- Function \`0x78edf5c\` directly calls \`0x78ff0ec\` at \`0x78edfe8\`. That target also has a FinanceKit xref for \`FinanceKit.Store.DataType.financial\`, and its direct caller records list \`0x78eda2c\` and \`0x78edf5c\`.
- Function \`0x78edf5c\` calls \`0x78ee090\` at \`0x78ee01c\`. The target function-start record groups five FinanceKit symbol references: \`UpdateFrequency.hourly\`, \`BackgroundDataType.transactions\`, \`accountBalances\`, \`accounts\`, and \`DataType.financial\`. Because several symbols share this function-start attribution bucket, this one call must not be described as five separate API calls.

This gives three distinct function contexts with direct FinanceKit-related call edges and two explicit return-bit tests after calls to the financial data-type constructor target. It substantially strengthens the evidence that FinanceKit code is on concrete internal call paths. It still does not establish launch-time reachability, exact runtime conditions, the precise behavior of the returned bit, or that every path executes on iOS 15/16. It also does not prove that these are the only FinanceKit use sites.

The branch-condition tracer initially used a 32-instruction lookback. The Run #203 artifact showed that this window was too short to recover the early callee-saved \`x21\` load in producer function \`0x78eda2c\`. The tracer has therefore been extended to a bounded 256-instruction same-function scan, and a regression test now places the definition 40 instructions before the branch. This remains a linear nearest-definition heuristic, not CFG-aware reaching-definitions analysis. Static checks for the regression-test commit \`c0317eb13e17579f318c410ac3c9a1976c016efa\` passed (Run #205: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52697491807). The corresponding full-IPA audit is pending at the time of this report.

### Status after this follow-up

| Milestone | Status |
|---|---|
| Run #203 full IPA xref/caller audit | Passed |
| FinanceKit direct caller paths and return-bit branches | Identified in three function contexts |
| Extended 256-instruction branch-source tracer | Implemented; static checks passed; full-IPA rerun pending |
| CFG-aware inter-block register dataflow | Not implemented |
| Complete FinanceKit availability / launch-reachability proof | Incomplete |
| ABI-safe missing-framework isolation | Incomplete |
| Modified IPA build and device validation | Not performed |

Device-verified compatibility remains **iOS 15: 0%; iOS 16.2: 0%**. No compatibility patch, signed IPA, or device result is claimed by this static research.



## Main-executable AppIntents call-site inventory — Run #203 artifact

The same pinned-IPA artifact also provides a more complete AppIntents picture for the main executable:

- 99 xref observations across 49 referenced slots.
- 92 xref function records; all 92 have matching caller records.
- 141 direct-call edges across 34 functions with at least one direct caller.
- No unmatched caller records.

Representative AppIntents symbol families in the address-level xref inventory include:
- \`IntentParameter.requestValue\` async entrypoint.
- \`EntityQuery.suggestedEntities\` and \`EntityQuery.results\` async entrypoints.
- \`ForegroundContinuableIntent.requestToContinueInForeground\`.
- \`IntentFile.withFile\` async entrypoint.
- \`CSSearchableIndex.indexAppEntities\` async entrypoint.
- \`IntentModes\`, \`IntentAuthenticationPolicy\`, \`IntentExecutionTargets\`, and \`InputConnectionBehavior\` metadata / enum references.

This is not a small isolated optional symbol: the main executable contains multiple AppIntents feature families, and caller records show numerous direct caller edges. The evidence points to a substantial AppIntents integration surface. However, the 99 observations include repeated references and metadata/witness/async entrypoint references; they are not 99 independent runtime calls. Caller edges likewise do not prove startup execution.

Compatibility implication:
- For iOS 15, AppIntents itself is an absent-framework dependency in this build, and the broad reference surface makes a one-symbol shim or simple minimum-version edit indefensible. A safe iOS 15 design would need to isolate the complete AppIntents-dependent feature surface, including metadata/conformance and async entrypoints, while preserving the non-AppIntents app path.
- For iOS 16.2, the framework exists, but this inventory alone does not establish that every referenced API is available in 16.2. Individual symbol availability and Swift ABI/metadata dependencies still need to be mapped before treating the AppIntents dependency as safe.

The next AppIntents analysis should group references by feature family and correlate their containing functions with callers and metadata/conformance records. This should precede any weak-linking or stub work.


## CFG reaching-definition analysis for framework callback gates — 2026-12-30

The callback-flow analyzer now includes a second-stage, bounded intraprocedural reaching-definition pass for the conditional branches that control identified callback relay/dispatch call blocks.

Implementation:
- Builds on the existing bounded direct-branch CFG and iterates block input/output states to a fixed point.
- Preserves multiple reaching definitions at control-flow joins rather than selecting the nearest textual instruction.
- Tracks tested GPRs for `cbz/cbnz/tbz/tbnz` and NZCV-producing instructions for conditional `b.*`.
- Treats `BL/BLR` as caller-saved register and NZCV clobber boundaries, with an explicit call-return pseudo-definition for x0.
- Labels merged values as reaching-definition sets; it does not evaluate branch predicates or claim runtime execution.

Regression coverage includes a two-path join where x21 is defined independently on each path, and a call-return-to-x0 followed by a conditional zero test.

Commits:
- `60ceea036825d0821717d8b5d1466689a8800ca4` — CFG reaching-definition implementation.
- `e0ec372d94c7e8354e03690c66fbc894cf9dd33e` — merge and call-return regression tests.

Validation:
- Static repository checks Run #598: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52699346129 — passed.
- Full IPA audits Run #206 and #207 were still running when this section was written:
  - https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52699340531
  - https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52699345977

The prior Run #205 full-IPA artifact independently confirms that the long-range linear scan now recovers the x21 definition at `0x78eda54: ldr x21, [x22, #0x130]` for the controlling `cbz x21` at `0x78edb90`. This is stronger register provenance than the earlier 32-instruction look-back, but it remains a single reaching textual definition; it does not establish what the loaded pointer represents or whether the branch is an OS-availability gate.

The new CFG pass is designed to address path joins, not to infer semantics. Remaining limitations include conservative partial-register/alias handling, unresolved indirect edges, and no path-condition evaluation.

## Current completion boundary

| Milestone | Status |
|---|---|
| Full-IPA static evidence collection and initializer/import inventory | Complete for pinned IPA |
| Framework xref/caller correlation and callback relay/dispatch patterns | Implemented; static evidence available |
| Long-range branch-condition source tracing | Implemented; Run #205 full-IPA audit passed |
| CFG reaching-definition analysis and join/call-return regression tests | Implemented; Run #598 static checks passed; full-IPA reruns pending |
| Full Swift/Objective-C dynamic dispatch and runtime reachability | Incomplete |
| Image-by-image ABI-safe dependency disposition | Incomplete |
| ABI-safe compatibility patch | Not started |
| Modified IPA build/signing | Not started |
| iOS 15 and iOS 16.2 installation/cold-launch/feature validation | Not performed |

**Device-verified compatibility remains 0% for iOS 15 and 0% for iOS 16.2.** The work completed here advances static reverse-engineering coverage; it does not yet constitute a compatible app build.


### CFG provenance regression correction

The first end-to-end regression attempt exposed an escaping defect in the newly added branch-instruction regular expressions: the two added pytest cases failed because the parser did not recognize the branch form. The failure was not treated as a successful audit. The regex escaping was corrected in commit `a6ecf2e0978c49a375f6b2c7df3705b9ebc28e64`.

- Full-IPA Run #207: failed at the static audit-test step (2 new tests failed; the IPA analysis stage was skipped): https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52699345977
- Corrective commit static repository checks Run #600: passed: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52699497169
- Corrective commit Full-IPA Run #208: pytest passed and IPA audit was running when this correction note was added: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52699497105

Run #206 was triggered by the earlier implementation-only commit and was still running; Run #208 is the authoritative rerun because it includes the regression tests and the corrected parser. No claim of CFG-dataflow full-IPA success is made until Run #208 completes.
