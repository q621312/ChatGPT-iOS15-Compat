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
