# Release Bind-Slot Code Cross-Reference — Run 23

Date: 2026-12-27
Pinned input: ChatGPT_1.2026.342.ipa
SHA-256: cee7a761ba17d570b27a7551db10a3e1e37803cd7c06a84c573bdd47d871b286
Workflow: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52127947991
Workflow commit: 789172c8160355aad3c74a7ccea2bbb1d707c822
Result: success.

## Scope

The workflow parsed chained dyld imports and bind sites from the actual main executable and ChatGPT.framework, then streamed a full ARM64 disassembly of ChatGPT.framework to find short-range ADRP-to-LDR/STR references to selected bind slots.

This is static code-reference evidence only. It does not establish function reachability, startup execution, API availability guards, or runtime dyld behavior. The scanner currently maps references to instruction addresses and imported symbols, not containing function names. It scanned the core framework only for code xrefs; the main executable was import/bind-site audited but not disassembled for xrefs in this run.

## Main executable: actual imports

The main executable imports:
- AppIntents: 357 distinct import records, 360 bind sites.
- ActivityKit: 3 import records, 3 bind sites.
- libswiftObservation: 8 import records, 9 bind sites.

The AppIntents import set is broad and includes protocols and metadata for EntityQuery, DynamicOptionsProvider, Intent, LiveActivityIntent, AppEntity, OpenIntent, AppShortcutsProvider, and related types. This is substantially more than a single optional API call. The main executable also binds directly to ActivityKit authorization metadata and Observation protocol/registrar symbols.

## ChatGPT.framework: code-reference scan

The scanner processed 40,811,847 disassembly instruction lines and selected 334 bind sites across the four target libraries. It found 76 static code references touching 33 unique bind slots:

| Library | Code references | Unique referenced slots |
|---|---:|---:|
| ActivityKit | 55 | 16 |
| FinanceKit | 13 | 10 |
| MarketplaceKit | 6 | 6 |
| libswiftObservation.dylib | 2 | 1 |
| Total | 76 | 33 |

### ActivityKit

References include state cases (active, stale, ended, dismissed, pending), Activity.update, Activity.end, push-token update iterators, content-update iterators, and authorization enablement updates. Static references are spread across multiple code regions, including 0x36d78e8, 0x3d8efc0, 0x3fc6ef8, and 0x520507c.

### FinanceKit

Code-reference hits include FinanceStore.DataType.financial..., BackgroundDataType.accounts, accountBalances and transactions, UpdateFrequency.hourly, authorizationStatus async metadata, requestAuthorization async metadata, and authorization status cases authorized, notDetermined, and denied.

Hits cluster around 0x78ee0e8–0x78eeddc and 0x78ff0f4. This is a candidate for function-level analysis, but no function identity or call reachability is established yet.

### MarketplaceKit

The six hits reference AppDistributor.current async metadata and distributor cases marketplace, appStore, testFlight, web, and other. They cluster around 0x8ef073c–0x8ef157c.

### Observation

Two references to Observation.ObservationRegistrar metadata were found, at 0xf13044 and 0x4a9958c, both loading the same bind slot. The import table contains nine bind sites for Observation, but the current instruction scanner found a direct code reference to only one unique slot. This does not mean the other bind sites are unused: references may use different instruction sequences, metadata tables, or paths outside the scanned short ADRP-to-LDR/STR pattern.

## Interpretation for back-deployment

1. iOS 15 remains the harder target. The main executable has a large AppIntents import surface (357 import records) plus direct ActivityKit and Observation imports. Replacing or hiding a few UI features cannot by itself remove these loader and metadata dependencies.
2. iOS 16.2 removes the OS-availability gap for AppIntents and ActivityKit, but it does not provide the iOS 17-era FinanceKit, MarketplaceKit, or Observation runtime. The framework contains direct code references to FinanceKit and MarketplaceKit APIs, and direct Observation metadata references.
3. The strongest next candidates for surgical analysis are the FinanceKit region around 0x78ee... and MarketplaceKit region around 0x8ef0..., followed by mapping all 55 ActivityKit references to containing functions.
4. The scanner's current ADRP + LDR/STR pattern is intentionally narrow. A zero-hit result for an import family must not be interpreted as no use.

## Validation and limitations

- The pinned IPA download was SHA-256 verified by the workflow.
- Chained import and bind-site parsing completed for both main executable and ChatGPT.framework.
- Full core-framework disassembly scan completed successfully.
- No unsupported pointer formats or invalid import ordinals were reported by the prior bind-site pass.
- No IPA files were modified, re-signed, or uploaded by this workflow.
- No iOS 15/16 device launch or feature test was performed.
- This report does not claim compatibility.

## Next engineering step

Extend the scanner to map each hit instruction to its nearest preceding function symbol / disassembly label, then analyze the complete containing function and its callers. Add a separate main-executable xref pass for AppIntents, ActivityKit, and Observation. Only after identifying function boundaries and call paths should a compatibility patch plan be designed.
