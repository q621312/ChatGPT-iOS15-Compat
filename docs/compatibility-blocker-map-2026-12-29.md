# iOS 15 / iOS 16.2 compatibility blocker map

**Evidence snapshot:** 2026-12-29  
**Pinned app:** ChatGPT 1.2026.342, build 48893747825  
**Pinned IPA SHA-256:** `cee7a761ba17d570b27a7551db10a3e1e37803cd7c06a84c573bdd47d871b286`

This document records static evidence only. It is not a compatibility claim and does not imply that a patched IPA has been produced or tested on a device.

## Latest successful audits

- [Legacy import-strength + bind-slot audit](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52474290278) — passed on commit `74e8c11276fadde39e5f4cd031b660a5425a1474`.
- [Missing-framework symbol and caller audit](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52474290140) — passed on the same commit; 119 tests passed.
- [Static repository checks](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52474290232) — passed.

The bind-slot audit reports:

| Mach-O image | Bind slots | Instruction references | Referenced slots | Slots without a recognized reference |
|---|---:|---:|---:|---:|
| Main executable | 372 | 198 | 49 | 323 |
| ChatGPT.framework | 341 | 154 | 34 | 307 |
| OpenAIXPlat.framework | 8 | 0 | 0 | 8 |

“Without a recognized reference” means only that the current conservative instruction scanner did not identify a supported address-materialization/load pattern. It does **not** mean the import is dead or safe to remove.

## Platform-specific risk evidence

### iOS 15

- The main executable has 315 strong AppIntents bind sites and 45 weak AppIntents bind sites in the pinned import inventory.
- The symbol-xref audit identified 99 code references to AppIntents in the main executable.
- The main executable's AppIntents error/type metadata includes references with direct callers; one observed function at `0x100067cbc` has two AppIntents metadata references and eight direct caller edges.
- This is a concrete loader and code-path risk, not merely a MinimumOSVersion metadata mismatch. Removing or weak-linking the framework wholesale would not establish safety.
- The same audit reports zero recognized main-executable code references to ActivityKit and libswiftObservation. That is a scanner result, not proof of absence across metadata, initializers, callbacks, or dynamically reached framework code.

### iOS 16.2

The ChatGPT.framework xref audit reports:

| Framework/library | Recognized code references |
|---|---:|
| ActivityKit | 55 |
| FinanceKit | 13 |
| MarketplaceKit | 6 |
| libswiftObservation.dylib | 2 |

ActivityKit is available on iOS 16 and should not be grouped with the iOS-17-era missing-framework blockers for iOS 16.2. FinanceKit, MarketplaceKit, and the Observation runtime remain the principal missing-framework concerns in this image.

The import-strength inventory previously recorded the following ChatGPT.framework strong/weak bind-site totals:

- ActivityKit: 95 strong / 1 weak
- FinanceKit: 14 strong / 9 weak
- MarketplaceKit: 8 strong / 0 weak
- Observation: 207 strong / 0 weak

OpenAIXPlat.framework has a further 8 strong Observation bind sites. Its current instruction-reference scan finds no direct code reference for those slots; initializer, metadata, and callback-mediated use remain open questions.

## What the current evidence does and does not establish

1. A strong bind to a framework absent on the target OS is a dyld-resolution risk. It must be addressed before the app can be considered launch-compatible.
2. A code xref establishes a static reference to a bind slot, not that the code executes during launch or that the import can be safely replaced.
3. A direct caller edge establishes a call-graph relation, not runtime reachability.
4. Swift generic metadata, protocol descriptors/conformances, async entry points, Objective-C `+load`, and static initializers may require runtime resolution even when a simple instruction scan finds no xref.
5. The scanner now clears register and loaded-bind provenance at each `LC_FUNCTION_STARTS` boundary, with a regression test for stripped local functions. This prevents cross-function stale-register matches.

## Next engineering gates

1. Correlate each missing-framework strong bind with initializer targets, Objective-C `+load` methods, and function-level callers.
2. Resolve indirect dispatch and Swift metadata/conformance references for the remaining Observation slots, especially in OpenAIXPlat.framework.
3. Classify each import as launch-critical, feature-lazy, metadata-only, or still-unresolved, with evidence for each classification.
4. Only then design per-framework ABI-safe shims or feature isolation. A placeholder framework or deployment-target edit is not a compatibility patch.
5. Produce separate iOS 15 and iOS 16.2 test builds, install them on the target devices, and validate cold launch, login, conversation, streaming, attachments, voice, and background/foreground behavior.

## Verified completion status

- Static import and reference inventory: **completed for the pinned IPA**.
- Startup reachability classification: **incomplete**.
- ABI-safe compatibility patch: **not started**.
- Patched IPA build and signing/install validation: **not started**.
- iOS 15 real-device compatibility: **0% verified**.
- iOS 16.2 real-device compatibility: **0% verified**.
