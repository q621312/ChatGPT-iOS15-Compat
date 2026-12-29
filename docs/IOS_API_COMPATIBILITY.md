# iOS API Compatibility — Initial Findings

## Baseline
- App version: 1.2026.342
- Bundle identifier: `com.openai.chat`
- Main architecture observed: ARM64
- Main executable minimum OS: iOS 18.0
- Reported SDK: iOS 27.2
- Core framework: `ChatGPT.framework/ChatGPT`

## Interpretation
The iOS 18.0 deployment target is a major barrier for iOS 15 and 16. Editing `Info.plist` is insufficient: Mach-O load commands and embedded frameworks declare deployment requirements independently; strong-linked frameworks or symbols absent from older iOS can block loading or fail at runtime; weak linking only helps when unavailable code paths are safely guarded; Swift runtime and ABI assumptions may impose additional constraints.

## Framework investigation queue
Initial static inventory showed references to modern frameworks including AlarmKit, FoundationModels, FinanceKit, MarketplaceKit, DeclaredAgeRange, ActivityKit, AppIntents, and VisionKit. This is an investigation queue, not proof that each is a hard startup dependency. Determine for each whether it is a load command or symbol dependency, strong- or weak-linked, its API availability, and whether the path is essential or replaceable.

## Current conclusion
Full native back-deployment from iOS 18 to iOS 15/16 is high-risk and potentially large. Feasibility cannot be established from deployment metadata alone. No compatibility claim should be accepted without reproducible load tests and feature-level validation.

## Confirmed baseline inventory update

A read-only scan detected 19 Mach-O files. Twelve iOS binaries declare a minimum of iOS 18.0, including the main executable, the core ChatGPT framework, OpenAIXPlat, and multiple extensions. The watchOS app and complications extension declare watchOS 26.0. The remaining bundled iOS frameworks have lower deployment targets, but they do not override the app/core iOS 18.0 requirements.

The core ChatGPT framework has 150 direct dylib load commands (126 strong, 24 weak). A dyld binding pass confirmed symbol references into several weak-linked frameworks, including AlarmKit, FoundationModels, PaperKit, Speech, and DeclaredAgeRange. Therefore, these dependencies are not merely decorative load-command entries: the core binary contains imported references to their APIs. Their actual runtime impact depends on availability guards and call paths, which have not yet been fully traced.

See [the detailed baseline report](../analysis/reports/BASELINE_1.2026.342.md) for counts, methods, and limitations.

## Target-specific loader-risk graph tooling (2026-12-27)

A new read-only tool, `scripts/compat_loader_graph.py`, builds a per-iOS-binary report from the locally held IPA's Mach-O load commands:

```sh
python scripts/compat_loader_graph.py /path/to/ChatGPT_1.2026.342.ipa --json loader-graph.json
```

It separates iOS 15.0 from iOS 16.2, ignores watchOS slices, distinguishes required load commands (strong/reexport/upward) from weak/lazy links, and resolves candidate embedded-framework edges by install-name basename. It reports the main executable and core-framework direct risks separately from extension-only risks. The script does not modify, extract, sign, or upload the IPA.

### Known dependency classification used by this pass

| Dependency | iOS 15.0 target | iOS 16.2 target | Why it is classified this way |
|---|---|---|---|
| AppIntents | Missing | Available | Introduced with iOS 16 |
| ActivityKit | Missing | Available | Introduced with iOS 16.1 |
| FinanceKit | Missing | Missing | Requires iOS 17.4-era platform support |
| MarketplaceKit | Missing | Missing | Alternative distribution framework is iOS 17.4-era |
| libswiftObservation.dylib | Missing | Missing | Observation runtime availability starts with iOS 17-era SwiftUI Observation |

The matrix is deliberately pinned to iOS 16.2, not all iOS 16 releases. It is a curated platform-availability set, not a complete SDK symbol database; exact runtime image contents still require target-device validation.

### Existing inventory cross-check

The current baseline report already establishes:
- Main executable: 34 strong and 28 weak direct dylib dependencies; strong links include AppIntents, ActivityKit, and libswiftObservation.
- ChatGPT.framework: 127 strong and 24 weak direct dylib dependencies; strong links include AppIntents, ActivityKit, FinanceKit, MarketplaceKit, and libswiftObservation.
- OpenAIXPlat.framework: strong link to libswiftObservation.
- Additional extensions independently contain some of these dependencies. Their presence does not mean they are all loaded in the normal foreground launch path.

The new graph tool makes these facts queryable per binary and prevents extension-only risks from being conflated with the main executable's direct load set. It also avoids treating a weak link as a guaranteed launch blocker. It does not yet prove runtime load order or whether a system dyld build supplies a compatibility stub.

### Validation

Synthetic tests cover:
- iOS 15 vs iOS 16.2 dependency classification;
- weak/lazy dependencies not being reported as hard blockers;
- embedded framework edge resolution;
- watchOS slices being excluded.

The tests run in the repository's standard static-check workflow. A successful synthetic test validates the graph logic, not the pinned IPA's runtime compatibility.

### Verified real-IPA target graph (Run 21)

The pinned Release IPA was processed successfully by the target-specific graph workflow. The full per-binary iOS 15.0 and iOS 16.2 result, including the exact affected images and direct dependency counts, is recorded in [RELEASE_LOADER_GRAPH_RUN21.md](../analysis/reports/RELEASE_LOADER_GRAPH_RUN21.md). Workflow evidence: [Run 52125718745](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52125718745). This confirms the static inventory against the actual pinned IPA; it is not a launch test and does not establish that patching these dependencies alone is sufficient.

### Verified symbol-level imports (Run 22)

The main executable and ChatGPT.framework chained-fixup import tables were parsed from the pinned Release IPA. Per-library strong/weak import-record counts and representative symbol families are documented in [RELEASE_SYMBOL_IMPORTS_RUN22.md](../analysis/reports/RELEASE_SYMBOL_IMPORTS_RUN22.md). The focused analysis workflow succeeded: [Run 52127465150](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52127465150); parser tests passed: [Run 52127465113](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52127465113). These are import-table facts, not call-site or runtime startup proofs.
The same report now includes a second pass that walks chained pointer pages and maps 134,397 bind sites across the main executable and ChatGPT.framework to their import records, with zero unsupported pointer formats and zero invalid import ordinals. See the report for per-library site counts and representative `__DATA_CONST` VM addresses.


### Verified bind-slot code cross-references (Run 23)

The actual Release IPA was disassembled and scanned for short ADRP-to-LDR/STR references to selected chained bind slots in ChatGPT.framework. The scan covered 40,811,847 instruction lines and found 76 references touching 33 unique slots across ActivityKit, FinanceKit, MarketplaceKit, and libswiftObservation. The main executable import audit separately found 357 AppIntents import records, 3 ActivityKit records, and 8 Observation records. These are static references, not proof of startup reachability or function-level execution. Full counts, representative symbols, instruction addresses, and limitations are documented in [RELEASE_BIND_XREFS_RUN23.md](../analysis/reports/RELEASE_BIND_XREFS_RUN23.md). Workflow evidence: [Run 52127947991](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52127947991).


## Run 86 — raw-address candidate section classification (2026-12-28)

The raw-address scan's sole 32-bit candidate for the selected framework hop-2 targets was mapped against the actual thin arm64 Mach-O file ranges in [Run 86](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52238400177). The candidate bytes at file offset `0xc6a0a9c`, representing target `0x8ef07a4`, map to segment `__TEXT` and section `__TEXT,__unwind_info`. This is unwind metadata, not a confirmed function-pointer slot or ordinary code reference. The earlier pointer hypothesis is therefore not supported by this hit.

The scanner has since gained section-based candidate labels and regression tests: unwind metadata, executable text (requires disassembly validation), non-executable sections (unproven pointer), and unmapped candidates. The labels describe file location only; they do not establish pointer semantics. The code and tests are committed; the full-IPA rerun and CI result for this classification enhancement are pending.

This finding does not change the established strong-link risk matrix. For iOS 16.2, the confirmed strong missing dependencies remain FinanceKit, MarketplaceKit, and libswiftObservation; for iOS 15, AppIntents and ActivityKit are additional strong-link risks. The next compatibility milestone is not another raw-byte scan: it is a reproducible load-time experiment or a minimal native compatibility prototype that can isolate one missing strong dependency without weakening unrelated functionality.


## Verified strong vs weak dylib load semantics (2026-12-28, Run CC892639)

A focused workflow parsed the pinned IPA's actual Mach-O load commands separately from chained per-symbol weak-import flags. This distinction matters: a weak symbol import does not make the containing dylib load weak.

The verified result is that every targeted missing-system dependency uses \`LC_LOAD_DYLIB\` (strong) in each primary image where it appears. There are zero \`LC_LOAD_WEAK_DYLIB\` or \`LC_LAZY_LOAD_DYLIB\` commands for these dependencies. The run parsed all three images with zero unsupported chained pointer formats and zero invalid import ordinals.

- Main executable: strong dylib loads for AppIntents, ActivityKit, and libswiftObservation. AppIntents has 312 strong and 45 weak import records (315/45 bind sites); ActivityKit 3/0 (3/0); Observation 8/0 (9/0).
- ChatGPT.framework: strong dylib loads for all five targets. AppIntents 7/0 (7/0); ActivityKit 67/1 (95/1); FinanceKit 14/9 (14/9); MarketplaceKit 8/0 (8/0); Observation 9/0 (207/0).
- OpenAIXPlat.framework: strong dylib load for libswiftObservation; 8 strong and 0 weak import records/bind sites.

This confirms a direct dyld loader risk rather than only a possible feature-call risk: on iOS 16.2 the main executable itself has a strong load dependency on libswiftObservation; on iOS 15 it additionally has strong load dependencies on AppIntents and ActivityKit. ChatGPT.framework adds strong load dependencies on FinanceKit and MarketplaceKit for iOS 16.2 and on all five targets for iOS 15. Exact framework load timing still requires startup tracing.

Evidence:
- [Focused real-IPA workflow Run 52248701712](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52248701712)
- Artifact ID \`18030113077\`, SHA-256 \`2106f0eae05184da02a7d74f90a58d4f6008a3c77c6e80027138bf7164744141\`
- Detailed measured tables and limitations: [RELEASE_DYLIB_LOAD_STRENGTH_RUN_CC892639.md](../analysis/reports/RELEASE_DYLIB_LOAD_STRENGTH_RUN_CC892639.md)

This is still static loader evidence, not an iOS 15/16 device launch test or a compatibility patch. Do not change only the dylib load command and assume safety: every affected bind site and code path must be made availability-safe or supplied with a valid compatible implementation.

### Exact install-name cross-check

A follow-up audit preserved exact install names. AppIntents, ActivityKit, FinanceKit, and MarketplaceKit resolve through absolute `/System/Library/Frameworks/...` install names; libswiftObservation resolves through `/usr/lib/swift/libswiftObservation.dylib`. These are OS paths, not `@rpath` references to an app-embedded copy. Evidence: [Run 52248966437](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52248966437), artifact `18030782438`. Exact paths are listed in the detailed [dylib-load report](../analysis/reports/RELEASE_DYLIB_LOAD_STRENGTH_RUN_CC892639.md).

## Startup initializer and Objective-C load audit (Run 52250240264)

The full startup trace counted 7 static initializer entries and 5 non-lazy Objective-C class slots in ChatGPT.framework, and 26 initializer entries and 18 non-lazy class slots in OpenAIXPlat. The main executable had no recognized static initializer section. The two frameworks contain 23 resolved non-lazy Objective-C `+load` methods in total. These counts establish early startup surfaces, not proof that every initializer fails on older iOS.

A targeted disassembly of ChatGPT.framework's `ODCConversionService +load` at `0x9aeb640` showed an indirect call through GOT slot `0xd3ba470`. The chained fixup resolves that slot to `_objc_release` from `/usr/lib/libobjc.A.dylib`, clearing this particular call as a false lead for missing-framework API use. The full findings and limitations are in [RELEASE_STARTUP_INITIALIZERS_RUN52250240264.md](../analysis/reports/RELEASE_STARTUP_INITIALIZERS_RUN52250240264.md).

The same successful run found 12 affected iOS binaries for the iOS 15 target and 9 for iOS 16.2, including app extensions. Extension executables are separate launch entry points and should be included in full-package compatibility, without assuming all are loaded during the main app launch.


### Static initializer target resolution (2026-12-28)

Run [52253009633](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52253009633) resolved all 33 compact `__init_offsets` entries into executable `__TEXT,__text`: 7 in `ChatGPT.framework`, 26 in `OpenAIXPlat.framework`, and none in the main executable. This establishes target mapping, not runtime execution or missing-API reachability. The JSON export's literal-`\\n` defect was corrected in the initializer audit writer and covered by a strict JSON parse regression test; a fresh workflow run is required to validate the corrected artifact. See [initializer target resolution report](../analysis/reports/RELEASE_INITIALIZER_TARGET_RESOLUTION_RUN52253009633.md).


### Initializer function call-edge disassembly (2026-12-28)

Run [52255095421](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52255095421) successfully disassembled all 33/33 resolved initializer functions: ChatGPT.framework has 14 direct BL calls and 1 indirect branch; OpenAIXPlat.framework has 81 direct BL calls and 26 indirect branches. Total: 95 direct call sites and 27 indirect branch sites. These are call edges, not API attribution or runtime reachability proof. A subsequent pass adds Mach-O symbol/section mapping; see [call-edge report](../analysis/reports/RELEASE_INITIALIZER_CALL_EDGES_RUN52255095421.md).


### Initializer direct-call symbol resolution (2026-12-28)

Run [52256284139](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52256284139) mapped direct branch targets through Mach-O section, symbol, and indirect-symbol tables. Corrected counts: 103 BL instructions (95 unique per-function direct-target edges), 27 BLR instructions, 0 BR instructions across 33 initializer functions. The mapped imported stub targets are runtime/libc/pthread/unwind/C++ symbols; none of the mapped direct imports names AppIntents, ActivityKit, FinanceKit, MarketplaceKit, or libswiftObservation. This is negative evidence only for direct initializer imports; it does not clear strong dylib load commands or indirect calls. One Objective-C stub and 26 local platform targets remain for follow-up. See [symbol-resolution report](../analysis/reports/RELEASE_INITIALIZER_SYMBOL_RESOLUTION_RUN52256284139.md).


### Initializer indirect-call classification (2026-12-28)

The first-hop expansion disassembled 16/16 local direct callees (1 core, 15 platform; 513 instructions total). The core initializer's lone BLR resolves through chained fixups to `___chkstk_darwin` in `/usr/lib/libSystem.B.dylib`, consistent with stack probing. The 26 platform initializer BLRs show several C++ virtual-dispatch and reference-counted destruction patterns; class identities remain partly unresolved. See [indirect-call classification report](../analysis/reports/RELEASE_INITIALIZER_INDIRECT_CALL_CLASSIFICATION_RUN52257211880.md). This narrows initializer risk but does not remove strong missing-framework load dependencies or replace device validation.


### Indirect-call global-slot fixup validation (2026-12-28)

The conservative last-register-definition resolver passed synthetic tests and the full IPA audit in [Run 52258178886](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52258178886). It resolves the core initializer's `BLR x16` at `0x9ad0ac0` through slot `0xd3ba6d8` to `___chkstk_darwin` in `/usr/lib/libSystem.B.dylib`; it rejects a false global-slot match in platform function `0x6c084`. See [global-slot fixup report](../analysis/reports/RELEASE_INDIRECT_GLOBAL_SLOT_FIXUP_RUN52258178886.md).


## Complete strong-symbol inventory for legacy blockers (Run 5, 2026-12-28)

The import-strength audit now exports the complete sorted strong/weak symbol-name inventory for each targeted missing framework, not only a 12-symbol sample. It also reports symbols present at both strengths and a conservative name-family count. The focused real-IPA audit passed: [workflow Run 52259006328](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52259006328). Artifact ID `18035745910`, SHA-256 `e14360211585ab4b04be6f79736135414734e62652e8f677ef8160bd6c1db04c`.

### Complete import inventory summary

| Image | Missing framework | Strong imports | Weak imports | Strong bind sites | Weak bind sites |
|---|---:|---:|---:|---:|---:|
| Main executable | AppIntents | 312 | 45 | 315 | 45 |
| Main executable | ActivityKit | 3 | 0 | 3 | 0 |
| Main executable | libswiftObservation | 8 | 0 | 9 | 0 |
| ChatGPT.framework | AppIntents | 7 | 0 | 7 | 0 |
| ChatGPT.framework | ActivityKit | 67 | 1 | 95 | 1 |
| ChatGPT.framework | FinanceKit | 14 | 9 | 14 | 9 |
| ChatGPT.framework | MarketplaceKit | 8 | 0 | 8 | 0 |
| ChatGPT.framework | libswiftObservation | 9 | 0 | 207 | 0 |
| OpenAIXPlat.framework | libswiftObservation | 8 | 0 | 8 | 0 |

Across these target imports, the audit found **zero symbol names imported both strongly and weakly** in the same image/library pair. The conservative name-family classifier marked all targeted strong imports as Swift-mangled names (312 AppIntents, 3 ActivityKit, 8 Observation in the main executable; 7 AppIntents, 67 ActivityKit, 14 FinanceKit, 8 MarketplaceKit, 9 Observation in ChatGPT.framework; 8 Observation in OpenAIXPlat). It found no Objective-C-runtime/selector or C/other names in this target set. This is a name-prefix classification, not a demangler or ABI proof.

### Engineering implication

This materially narrows the compatibility approach: these blockers are not a small set of plain C functions or Objective-C classes that can be replaced with trivial symbol stubs. They include Swift generic metadata, protocol descriptors/conformance records, async entry points, and value/type metadata. A valid compatibility layer would need to preserve the exact Swift ABI and type layout, or the affected code must be removed/rewritten as a coherent feature boundary. Weakening only the dylib load command remains unsafe.

The full inventory is retained in the workflow artifact so subsequent work can group symbols by Swift type/protocol and map them to call sites. This is still static evidence; no patched IPA or iOS 15/16 device launch has been demonstrated.


### Swift symbol demangling pass

The full inventory from artifact `18035745910` was independently demangled with Apple's Swift symbol demangler. This confirms the dependency families at the API/type level:

- **AppIntents (main executable):** the strong import set is dominated by `AppIntent`, `IntentParameter`, `IntentResult`, `EntityQuery`, `AppShortcutsProvider`, `AppShortcutPhrase`, `IntentFile`, and related generic/protocol metadata. The core framework's seven strong imports are narrower: `AppDependencyManager`, `IndexedEntity`, `LiveActivityIntent`, and `CSSearchableIndex.deleteAppEntities`.
- **ActivityKit (ChatGPT.framework):** the 67 strong imports cover `Activity`, state/content/push-token update sequences and iterators, `ActivityAttributes`, `ActivityContent`, authorization information, and activity update/end operations. The main executable's three imports are specifically `ActivityAuthorizationInfo` initialization, metadata, and `areActivitiesEnabled`.
- **FinanceKit:** the 14 strong imports are concentrated in `FinanceStore` data availability, authorization status/request, shared store, and the `AuthorizationStatus`/data-type metadata and cases.
- **MarketplaceKit:** all eight strong imports are `AppDistributor` enum cases, current distributor lookup, and type metadata.
- **Observation:** the strong import sets across all three images share the same eight/nine-symbol family: `ObservationRegistrar` initialization, access/willSet/didSet/withMutation, metadata, and the `Observable` protocol descriptor; the core framework also imports `withObservationTracking`.

This makes the next patching priority clearer: the iOS 16.2 target has three different compatibility surfaces, not one generic “missing framework” problem. Observation is used by all three primary images and has 224 strong bind sites in the core framework alone; FinanceKit and MarketplaceKit have smaller, feature-specific API sets; AppIntents and ActivityKit add further iOS 15-only risk. A shim must still reproduce Swift ABI metadata/conformances correctly, and a feature-removal strategy must trace the callers before deciding which paths can be disabled.


## Symbol-to-bind-slot map (Run 7, 2026-12-28)

The audit now exports every targeted import symbol with its chained bind-site VM address, file offset, segment, and strong/weak flag. This gives the next disassembly stage concrete pointer slots to trace back to code references. It is **not yet a direct call-site map**: these addresses identify dyld bind slots, not the machine instructions that consume them.

- Focused real-IPA audit: [Run 52260001999](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52260001999), passed.
- Static repository checks: [Run 52260002068](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52260002068), passed.
- Artifact ID: `18034133736`; SHA-256: `5774b3474b1025d3fa7aed8e15e9049ad67f1535be65356d60b55096fd261a14`.

### Mapped strong bind slots by image

| Image | Framework | Unique strong symbols | Strong bind slots |
|---|---|---:|---:|
| Main executable | AppIntents | 312 | 315 |
| Main executable | ActivityKit | 3 | 3 |
| Main executable | libswiftObservation | 8 | 9 |
| ChatGPT.framework | AppIntents | 7 | 7 |
| ChatGPT.framework | ActivityKit | 67 | 95 |
| ChatGPT.framework | FinanceKit | 14 | 14 |
| ChatGPT.framework | MarketplaceKit | 8 | 8 |
| ChatGPT.framework | libswiftObservation | 9 | 207 |
| OpenAIXPlat.framework | libswiftObservation | 8 | 8 |

All imported symbols in these image/framework pairs map to at least one bind slot in this run; no target symbol was left without a mapped slot. Some symbols have multiple slots: the most significant case is ChatGPT.framework's `Observation.Observable` protocol descriptor, with **199 bind slots**. ActivityKit's protocol/type metadata also repeats across multiple locations (up to five slots per symbol in the largest groups).

### Immediate engineering priorities

1. **Observation first:** map references to the 199 `Observable` bind slots in ChatGPT.framework and the eight registrar API slots. This should establish whether they are concentrated in a small number of generic metadata/type sections or spread through runtime code.
2. **FinanceKit and MarketplaceKit next:** their imports are few (14 and 8 strong slots in ChatGPT.framework respectively), making caller-level isolation a tractable first candidate. The presence of Swift enum case constructors and metadata still means a no-op symbol shim is not automatically safe.
3. **AppIntents and ActivityKit:** main executable AppIntents has 315 strong bind slots; core ActivityKit has 95. They likely need separate feature-boundary analysis rather than a blanket loader rewrite.

The next audit stage must identify every ADRP/LDR or equivalent reference to these pointer slots, then walk the consuming functions and callers. Until that is done, no symbol should be marked safe to weak-import, stub, or remove.


## 2026-12-28 exact bind-slot instruction trace (Run 52265787131)

The repaired LLVM parser completed against the pinned Release v1 IPA. This is a static
instruction-reference inventory, not a complete ARM64 data-flow proof or runtime reachability
proof. It matches ADRP/ADD/LDR address calculations in `__text` to chained dyld bind slots.

| Image | Bind slots examined | Instruction references | Distinct slots referenced |
|---|---:|---:|---:|
| Main executable | 372 | 198 | 49 |
| ChatGPT.framework | 341 | 154 | 34 |
| OpenAIXPlat.framework | 8 | 0 | 0 |

Main executable references:
- AppIntents: 198 references (142 strong-import references, 56 weak-import references).
- The references include intent metadata, parameter/result protocols, entity queries,
  shortcut/phrase types, and intent execution/continuation APIs.
- This confirms that AppIntents is not merely an unused load-command dependency in the
  main executable. It is referenced by code/data-address sequences in the executable text.

ChatGPT.framework references:
- ActivityKit: 110 references (108 strong, 2 weak), including Activity state/content
  updates, push-token update iterators, authorization update iterators, and end/update APIs.
- FinanceKit: 26 references (18 strong, 8 weak), including FinanceStore authorization,
  background-data types, update frequency, and authorization-status cases.
- MarketplaceKit: 12 strong references, including AppDistributor cases and current lookup.
- AppIntents: 2 strong references, including CSSearchableIndex entity deletion.
- libswiftObservation: 4 strong references to ObservationRegistrar metadata.
- These references confirm concrete use sites; they do not by themselves establish which
  code paths execute during cold launch or whether a compatibility shim can preserve ABI.

OpenAIXPlat.framework:
- The image contains 8 Observation bind slots, but this scan found no exact ADRP/ADD/LDR
  references to them in `__text`. This is not evidence that the dependency is unused:
  references may be emitted through other instruction forms, chained-fixup-backed data,
  compiler-generated metadata, or indirect access patterns outside this scanner's scope.

Important limitations and next analysis:
- The original Run 52265787131 did not resolve function ownership. The follow-up Run 52268484136 now maps each hit to the nearest preceding `LC_FUNCTION_STARTS` entry; see the function-level results below.
- Indirect branch observations are not a complete call graph. In particular, BR/BLR
  register provenance, register clobbers, and tail-call paths need stronger validation.
- A nonzero bind-slot reference proves a static address reference, not that it is reached
  at startup. A zero result only means this specific instruction pattern did not match.
- No load-command rewriting, weak-link conversion, shim injection, or IPA patch is considered
  safe on this evidence alone.


## Function ownership resolution (Run 52268484136)

The next scan successfully decoded the pinned IPA's Mach-O `LC_FUNCTION_STARTS` data and assigned each matching bind-slot load to the nearest preceding function start. This removes the previous limitation where every hit had a null `function` field.

- Full IPA audit: [Run 52268484136](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52268484136), passed.
- Static checks: [Run 52268484297](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52268484297), passed.
- Artifact ID: `18038607856`; SHA-256: `a45c22a723e48af70eb2de9b22c8f96401cc158eee9b5e3459fa63f7cf3d1a86`.

### Function-level reference coverage

| Image | Framework | Instruction references | Distinct bind slots | Distinct owning functions |
|---|---|---:|---:|---:|
| Main executable | AppIntents | 198 | 49 | 92 |
| ChatGPT.framework | ActivityKit | 110 | 16 | 34 |
| ChatGPT.framework | FinanceKit | 26 | 10 | 7 |
| ChatGPT.framework | MarketplaceKit | 12 | 6 | 2 |
| ChatGPT.framework | AppIntents | 2 | 1 | 1 |
| ChatGPT.framework | libswiftObservation | 4 | 1 | 2 |
| OpenAIXPlat.framework | libswiftObservation | 0 | 0 | 0 resolved by this scanner |

The main executable's 198 AppIntents instruction references are spread across **92 distinct function-start ranges**. In ChatGPT.framework, ActivityKit references occupy 34 function ranges, FinanceKit 7, MarketplaceKit 2, AppIntents 1, and Observation 2. The core framework therefore has 46 distinct function ranges containing at least one hit across these target frameworks (some functions may reference more than one framework).

### What this changes

1. We can now group each import's instruction references by a concrete function address, rather than treating the whole binary as one undifferentiated consumer.
2. MarketplaceKit is the narrowest candidate for further caller analysis in ChatGPT.framework: six bind slots are referenced from two function ranges. FinanceKit spans seven ranges. These are analysis priorities, **not yet safe feature-removal boundaries**.
3. ActivityKit is much more distributed (34 function ranges), and main-executable AppIntents is distributed across 92 ranges. Blanket removal or weak-linking is not justified.
4. OpenAIXPlat still has eight Observation bind slots and no matches under this scanner's ADRP/ADD/LDR-in-`__text` model. The result remains inconclusive for those slots.

### Validation and limitations

The audit's focused tests include decoding ULEB128 function-start deltas and assigning an instruction to the nearest preceding function start. Both the full IPA audit and repository static checks passed. The function address is a Mach-O function-start boundary, not a recovered source-level symbol name. This analysis still does not prove runtime reachability, complete indirect-call provenance, or cold-start execution. It does not make any Swift ABI shim or binary patch safe by itself.


## Direct BL caller/callee mapping (Run 52271349330)

The direct-call pass now retains only BL edges for which either the caller or the
resolved containing target function is among the functions that reference a
missing-framework bind slot. This keeps the call graph focused while preserving
both inbound callers and outbound callees of affected functions.

- Full IPA audit: [Run 52271349330](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52271349330), passed.
- Static repository checks: [Run 52271349139](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52271349139), passed.
- Artifact ID: `18039588914`.
- Artifact contents: `bind-slot-instruction-references.json` and
  `legacy-import-strength.json`.

### Direct-call edge inventory

| Image | BL edges retained | Affected-function references | Exact target equals function start |
|---|---:|---:|---:|
| Main executable | 3,430 | 198 | 3,124 |
| ChatGPT.framework | 1,714 | 154 | 1,500 |
| OpenAIXPlat.framework | 0 | 0 | 0 |

The 3,430 and 1,714 edge counts are not the total binary BL counts. They are the
filtered edges whose caller or resolved target function touches an affected
function. The scanner resolves a target address to the nearest preceding
`LC_FUNCTION_STARTS` entry. This is a containing-function association, not proof
that every non-exact target is a valid function entry. A follow-up parser change
now exports both `target_is_function_start` and
`target_offset_from_function_start`, so exact entry-point targets can be
distinguished from interior targets rather than silently treating both alike.

### Per-framework caller/callee footprint

| Image / framework | Affected functions | Incoming BL edges | Unique incoming caller functions | Outgoing BL edges | Unique outgoing target functions |
|---|---:|---:|---:|---:|---:|
| Main / AppIntents | 92 | 290 | 118 | 3,184 | 530 |
| ChatGPT.framework / ActivityKit | 34 | 60 | 25 | 1,468 | 302 |
| ChatGPT.framework / FinanceKit | 7 | 10 | 3 | 138 | 42 |
| ChatGPT.framework / MarketplaceKit | 2 | 2 | 1 | 46 | 17 |
| ChatGPT.framework / AppIntents | 1 | 4 | 2 | 0 | 0 |
| ChatGPT.framework / Observation | 2 | 0 | 0 | 0 | 0 |

Edges may be counted for more than one framework when a function touches multiple
frameworks. Outgoing edges include calls to ordinary helpers and runtime/library
functions; they do not imply that those callees themselves depend on the missing
framework. Likewise, incoming callers are static direct BL callers, not proof of
runtime reachability or launch-time execution. Virtual dispatch, BLR/BR, Swift
async continuations, data-driven dispatch, and calls from outside the scanned
`__text` section remain incomplete.

### Engineering interpretation

- MarketplaceKit remains the smallest statically referenced surface in
  ChatGPT.framework: two affected functions, two inbound BL edges, and 46
  outbound edges. This is a useful candidate for a manually inspected feature
  boundary, but is not yet a safe deletion boundary.
- FinanceKit occupies seven functions and has three distinct direct caller
  functions. It is also a tractable candidate for deeper call-chain and feature
  ownership inspection.
- ActivityKit is substantially broader: 34 affected functions and 25 distinct
  incoming caller functions. A single wrapper-level bypass is unlikely to cover
  all its uses.
- Main-executable AppIntents is broadly distributed across 92 functions and 118
  distinct direct callers, making blanket removal particularly risky.
- Observation currently has bind-slot references in two ChatGPT.framework
  function ranges but no direct BL edges in the filtered graph. This does not
  mean the API is unused: protocol descriptors and metadata can be consumed
  through data references, indirect calls, or compiler-generated paths.

The scanner's output remains static evidence. The new exact-target fields are
intended to prevent the nearest-preceding-function heuristic from being
mistaken for exact function-entry resolution. No compatibility shim or binary
patch is approved by these results alone.


## Latest symbol-aware audit and duplicate-bind correction (Run 52424524680)

The full audit for commit `c7a9f856b253484d094dfc42c33b1e2b0882d752` completed successfully.
The scanner's symbol-name enrichment ran across all three primary Mach-O images, and
the full IPA artifact was uploaded.

- Full IPA audit: [Run 52424524680](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52424524680), passed.
- Artifact ID: `18103528480`; artifact digest:
  `sha256:9dc6f00ebd7c8dedba74db5820be1a27acf4a51ac7cb4567485cbaa09767c7d0`.
- Artifact includes `bind-slot-instruction-references.json` and
  `legacy-import-strength.json`.

The scan reproduced the earlier instruction-reference counts exactly:

| Image | Target bind slots | References | Referenced slots | Unreferenced slots |
|---|---:|---:|---:|---:|
| Main executable | 372 | 198 | 49 | 323 |
| ChatGPT.framework | 341 | 154 | 34 | 307 |
| OpenAIXPlat.framework | 8 | 0 | 0 | 8 |

The two main-executable indirect-branch records were byte-for-byte equivalent
semantic observations: both referred to the same `br x2` at `0x10006a450`,
in function range `0x10006a448`, through the AppIntents bind slot
`0x1000b8070` for the `IntentAuthenticationPolicy.requiresAuthentication`
enum case. The unique observation count is therefore one, not two. This is a
reporting duplication, not evidence of two distinct callsites.

A follow-up correction deduplicates identical framework/symbol/weakness metadata
for a repeated bind-slot address before instruction tracing:
- Scanner change: `26cdc541b83281891d899f16cc4a06aef33e1fbe`.
- Regression fixture correction: `c1e99aee56379f6d1daab691460af9ab33ff6198`.
- Both commits triggered fresh CI runs; the follow-up run is
  [52426605674](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52426605674)
  and was queued at the time of this report.

The symbol-name enrichment currently yielded no exact-address local symbol names
for the 5,144 filtered direct-call edges (3,430 main, 1,714 ChatGPT.framework).
This means the binary's available symbol table did not provide exact-address
names for these function starts/targets under the current parser; it does not
mean those functions lack code or cannot be analyzed. Their function-start
addresses and edge relationships remain available.

OpenAIXPlat's eight Observation slots remain unresolved by this scanner's narrow
ADRP/ADD/LDR-in-`__text` model. Its large disassembly contains ADRP, LDR, ADD,
BLR, BR, and BL instructions, so the zero-hit result is not a parser-wide
disassembly failure. It is still not proof of non-use: chained-fixup data,
metadata references, other addressing forms, and indirect access patterns need
separate coverage.

This audit and deduplication improve static evidence quality only. They do not
change the compatibility status: no patched IPA has yet passed iOS 15 or iOS
16.2 device installation, cold launch, login, chat, streaming, attachments,
voice, or background/foreground validation.


## Indirect bind-slot observation deduplication (Run 52428542161)

The follow-up scanner change deduplicates identical indirect-branch observations after bind-slot metadata has been expanded. This closes the remaining duplicate-count issue found in Run 52424524680: a single instruction could previously appear twice when duplicate metadata records referred to the same slot.

- Scanner commit: `22ae0db90322200d1b55c25e5a3f254bef62e752`.
- Regression-test commit: `292fed17ab66815d36dce43d709c3ddd13bbca67`.
- Full IPA audit: [Run 52428542161](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52428542161), passed.
- Static checks: [Run 52428542054](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52428542054), passed.
- Artifact ID: `18107526048`; digest: `sha256:19616583bc217ebccf80c87ead707e419ffc2f39604b8e27739db9d22c369a6e`.

### Re-audited reference counts

| Image | Target bind slots | Instruction references | Referenced slots | Unreferenced slots | Unique indirect branch observations |
|---|---:|---:|---:|---:|---:|
| Main executable | 372 | 198 | 49 | 323 | 1 |
| ChatGPT.framework | 341 | 154 | 34 | 307 | 0 |
| OpenAIXPlat.framework | 8 | 0 | 0 | 8 | 0 |

The main executable now reports exactly one indirect observation: `br x2` at `0x10006a450`, in function range `0x10006a448`, through bind slot `0x1000b8070`, for AppIntents symbol `IntentAuthenticationPolicy.requiresAuthentication`. This matches the semantic interpretation of the two duplicate records in the prior audit. The 198/154 instruction-reference totals and 49/34 referenced-slot totals are unchanged; only the duplicate indirect-branch observation count was corrected.

The new focused regression test supplies duplicate metadata entries for one bind slot and verifies that the same branch instruction is emitted once. Both the focused audit stage in the full IPA workflow and the independent repository static-check workflow passed.

This is a static-analysis correctness improvement only. It does not establish runtime reachability, solve the unresolved eight OpenAIXPlat Observation slots, provide Swift ABI replacements, or change device compatibility status. No patched IPA has been produced or validated on iOS 15 or iOS 16.2.

## Callback-pair base-register provenance (Run 52431186734)

The callback-pair audit was extended to record the last visible same-function
write to the base register used by each paired load/store. If no write is found
before the observation, the report now labels the register as
`inherited_at_function_entry`. This is deliberately weaker than claiming that
two functions use the same object: the register may carry different values at
different entries.

- Scanner change: `dbdd5ec7d862b68f6ea96c0fba0fd38a4b77d62d`.
- Regression tests: `0ded46b1caa5f09c85e4aa192147cac28fe8e6c3`.
- Full pinned-IPA audit: [Run 52431186734](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52431186734), passed.
- Static repository checks: [Run 52431186660](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52431186660), passed.
- Artifact ID: `18106733561`; digest:
  `sha256:be34e514a9c6d3a8d92b617b97d927f23f2963dc0aed04f6ab883d29b948a8a3`.

### New callback-pair observations

The new artifact reports 17 paired load/store observations across four selected
ChatGPT.framework functions and two cross-function pair correlations:

| Base register / offset | Register pair | Store function | Load function | Base origin |
|---|---|---|---|---|
| x22 + 0x198 | x8, x20 | 0x78eda2c | 0x78edf5c | inherited at each function entry |
| x22 + 0x1a8 | x8, x20 | 0x78eda2c | 0x78edf5c | inherited at each function entry |

In function `0x78eda2c`, the paired values are stored at
`0x78edbc8` and `0x78edbd8`; in `0x78edf5c`, the corresponding pairs are
loaded at `0x78edfa8` and `0x78edfb4`, then invoked through `blr x8`.
Neither function writes x22 within its scanned body. The data therefore supports
a matching field-layout/callback-pair pattern, but does not yet establish that
the two functions receive the same context object or that the callback is
reachable on a normal user path.

The direct-BL caller report lists zero direct callers for these selected
function-start addresses. That is compatible with compiler-generated async
continuation or indirect dispatch, but does not prove either mechanism. A
separate raw-pointer scan found one 4-byte aligned raw occurrence of
`0x8ef07a4` inside `__TEXT,__unwind_info`; the scanner classifies it as an
unwind-metadata candidate, explicitly not function-pointer evidence. No safe
callback ownership or patch boundary can be inferred from that hit.

The scanner now emits the base-origin evidence in the JSON artifact, and tests
cover both inherited entry registers and a same-function reassignment
(`mov x22, x0`). This improves the audit's ability to reject false cross-function
object-identity assumptions. It does not resolve the missing Swift ABI symbols,
provide compatibility shims, or change device compatibility status.


## ARM64 callback base-register classification and parser correction (Run 52440780709)

The callback-pair scanner now distinguishes ARM64 callee-saved registers from
caller-saved registers and records whether the base register is visibly saved
to the stack before a paired field access. This is ABI preservation evidence,
not proof of shared object identity.

- Scanner/test baseline commit: `48f9640d3a2e423cf2f86fe145c7c8f31cf6298a`.
- Full pinned-IPA audit: [Run 52440780709](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52440780709), passed.
- Static repository checks: [Run 52440780764](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52440780764), passed.
- Artifact ID: `18110882401`; digest:
  `sha256:ec813f6c21182e0968bf39900f092c33a4404609f64b9e984a39355b0f2f0f46`.

The artifact reproduces 17 pair observations across four selected framework
functions and two matching cross-function field layouts:

| Base + offset | Pair | Store function | Load function | ABI evidence |
|---|---|---|---|---|
| x22 + 0x198 | x8, x20 | 0x78eda2c | 0x78edf5c | x22 callee-saved; stack-preserved |
| x22 + 0x1a8 | x8, x20 | 0x78eda2c | 0x78edf5c | x22 callee-saved; stack-preserved |

The store sites are followed by `blr x8`; the matching load sites are also
followed by `blr x8`. Both functions inherit x22 at entry and preserve it to
their own stack frames. This strengthens the interpretation that x22 is a
long-lived context/base register in these functions, but does not establish
that both entries receive the same object instance, identify the callback's
ultimate target, or prove runtime reachability.

The same audit retained the existing limitations: selected-function indirect
disassembly is not a whole-program call graph; the six framework xref indirect
sites are classified as object-field loads rather than imported-symbol calls;
and no direct-BL caller was found for the four selected callback functions.
These are unresolved analysis boundaries, not evidence that the functions are
dead or safe to remove.

A subsequent hardening change (commit
`1d218059e5346f9f6e322d0ee35d69e2360928b7`) prevents the scanner from
attributing a later `blr` to a loaded callback register if that register is
overwritten in between. Its regression tests and fresh full-IPA audit are
tracked separately; do not treat that newer change as validated until its CI
runs complete.

No compatibility shim or binary patch is justified by these findings. No
patched IPA has passed installation, cold launch, login, chat, streaming, or
other feature tests on iOS 15 or iOS 16.2.


## Run 52443545151 — expanded ARM64 bind-slot reference scan (2026-12-29)

The latest full-IPA workflow completed successfully against the pinned Release v1 IPA at commit `047fa70b3c2116c8d0712237a72b161e3885b7f7`. All workflow steps passed, including the instruction-reference trace and evidence upload. Artifact: `release-v1-legacy-import-strength`, artifact ID `18112834843`, SHA-256 `4bb9a4fbeca23b8374e7f7cf866ed73bc8041a15f8b37e5a550631bc2a91e7c4`.

The scanner now carries bind-slot and loaded-binding provenance through three additional ARM64 register-copy aliases: `orr Xd, xzr, Xn`, `add Xd, Xn, #0`, and `lsl Xd, Xn, #0`. A regression test exercises all three aliases through an indirect branch. The zero-offset ADD case is intentionally recognized before generic ADD address arithmetic.

### Measured instruction-reference results

| Image | Selected bind slots | Instruction references | Unique referenced slots | Unreferenced slots | Indirect bind branches |
|---|---:|---:|---:|---:|---:|
| Main executable | 372 | 198 | 49 | 323 | 1 |
| ChatGPT.framework | 341 | 154 | 34 | 307 | 0 |
| OpenAIXPlat.framework | 8 | 0 | 0 | 8 | 0 |

The main executable's 198 instruction references are all AppIntents references: 142 strong-import and 56 weak-import reference observations. The one recognized indirect bind branch is at `0x10006a450` (`br x2`), loading the AppIntents symbol `IntentAuthenticationPolicy.requiresAuthentication` from bind slot `0x1000b8070`; that import is strong.

ChatGPT.framework's 154 references cover 34 unique bind slots: ActivityKit 110 observations (108 strong, 2 weak), FinanceKit 26 (18 strong, 8 weak), MarketplaceKit 12 (all strong), AppIntents 2 (both strong), and libswiftObservation 4 (all strong). OpenAIXPlat.framework's eight selected Observation bind slots still have no exact code reference found by this scanner.

### Interpretation and limits

The expanded scan provides more precise code-reference evidence, but the 323/307/8 unreferenced-slot counts are **not proof of dead code**. The scanner recognizes a bounded family of ADRP/ADD/LDR patterns and the newly added register-copy aliases; it is not a complete ARM64 data-flow engine. References through other instruction forms, data sections, pointer tables, runtime registration, async continuations, or dynamic dispatch may remain undetected. A bind-slot load is also not proof that the containing function is reachable during startup.

The strong missing-framework load dependencies documented above remain unresolved. No IPA patch has been produced and no iOS 15 or iOS 16.2 device launch has been validated. This run is an audit milestone, not a compatibility milestone.


## Run 52463748284 — signed-offset bind-slot tracing and fresh pinned-IPA audit (2026-12-29)

The full audit completed successfully against the pinned Release v1 IPA at
commit `5f9248d21fed3deb69db01e3773f49cfaf71b4a8`. The independent static
validation workflow [Run 52463748337](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52463748337)
also passed. The full audit [Run 52463748284](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52463748284)
passed the Python compile/focused tests, pinned IPA verification, three-image
import audit, bind-slot instruction-reference scan, and artifact upload.

Artifact: `release-v1-legacy-import-strength`, ID `18121990838`,
SHA-256 `6922093d5f54b0ba30a532e18d5a2fc8c970c2839ab44229e63ff62ee4934039`.

### Scanner coverage added

The bind-slot scanner now recognizes register-address provenance through
`sub Xd, Xn, #imm` and signed-offset `ldur Xd, [Xn, #imm]` in addition to
the previously supported ADRP/ADD/LDR and register-copy forms. Tests cover
negative offsets and ensure a clobbered base register cannot retain stale
address provenance. The independent static workflow passed these focused
synthetic Mach-O tests.

### Fresh measured results

| Image | Selected bind slots | Instruction references | Unique referenced slots | Unreferenced slots |
|---|---:|---:|---:|---:|
| Main executable | 372 | 198 | 49 | 323 |
| ChatGPT.framework | 341 | 154 | 34 | 307 |
| OpenAIXPlat.framework | 8 | 0 | 0 | 8 |

These totals match the preceding expanded scan. The newly supported instruction
forms did not increase the number of exact matches in this IPA. This is a
useful negative result: it shows the new patterns are tested and included in
the scan, but does not imply that the remaining slots are unused. The scanner
still is not a complete ARM64 data-flow, pointer-table, dynamic-dispatch, or
runtime-reachability analysis.

### Next investigation boundary

The highest-value unresolved work is to identify the owners and initialization
paths for strong Swift ABI imports, especially Observation references in
ChatGPT.framework and OpenAIXPlat.framework, and to determine which code paths
are essential to cold launch versus optional feature paths. The current scan
does not justify weak-link conversion or placeholder framework implementations.

No compatibility IPA was produced in this run. No installation, cold-launch,
login, chat, or streaming test on iOS 15 or iOS 16.2 is claimed.
