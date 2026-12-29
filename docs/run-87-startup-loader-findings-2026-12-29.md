# Run 87 startup and loader-risk findings — 2026-12-29

## Scope and reproducibility

- Repository commit: `9dd41a3c2e1bdad0b7f71cd0740edfb294320729`
- Workflow: [Trace startup paths from pinned Release IPA, run 87](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52478207108)
- Static validation: [run 513](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52478207125)
- Pinned artifact: `ChatGPT_1.2026.342.ipa`
- SHA-256 verified by CI: `cee7a761ba17d570b27a7551db10a3e1e37803cd7c06a84c573bdd47d871b286`
- Both workflows completed successfully. Run 87 uploaded `release-v1-legacy-import-strength` (artifact ID `18126179505`, 14-day retention).

This report records static Mach-O evidence only. It does not claim that any code path is dynamically reached or that a modified IPA has been tested on a device.

## Newly reconfirmed target-specific strong imports

The run's import-strength audit reports the following records/bind sites. “Missing” is relative to the target OS version encoded in the audit's availability map.

| Image | Framework / dylib | Missing iOS 15 | Missing iOS 16.2 | Strong records | Weak records | Strong bind sites | Weak bind sites |
|---|---|---:|---:|---:|---:|---:|---:|
| ChatGPT executable | AppIntents | yes | no | 312 | 45 | 315 | 45 |
| ChatGPT.framework | AppIntents | yes | no | 7 | 0 | 7 | 0 |
| ChatGPT.framework | ActivityKit | yes | no | 67 | 1 | 95 | 1 |
| ChatGPT.framework | FinanceKit | yes | yes | 14 | 9 | 14 | 9 |
| ChatGPT.framework | MarketplaceKit | yes | yes | 8 | 0 | 8 | 0 |
| ChatGPT.framework | libswiftObservation.dylib | yes | yes | 9 | 0 | 207 | 0 |
| OpenAIXPlat.framework | libswiftObservation.dylib | yes | yes | 8 | 0 | 8 | 0 |

Important interpretation:

- AppIntents and ActivityKit are iOS 15 compatibility blockers, but the audit marks them present on iOS 16.2. They must not be treated as iOS 16.2 missing-framework failures.
- FinanceKit, MarketplaceKit, and libswiftObservation are missing on both target OS versions in this audit. Their strong imports remain a hard loader/ABI risk until their use is safely isolated or removed.
- FinanceKit's weak imports do not neutralize its separate strong imports.
- Observation has a disproportionate bind footprint in ChatGPT.framework: 9 strong import records correspond to 207 strong bind sites. This is not safely addressed by changing only the dylib load command.

## Initializer evidence

The initializer-target audit completed with every initializer offset resolving into a text section:

| Image | Initializer entries | Resolved to text |
|---|---:|---:|
| Main executable | 0 | 0 |
| ChatGPT.framework | 7 | 7 |
| OpenAIXPlat.framework | 26 | 26 |
| **Total** | **33** | **33** |

The OpenAIXPlat Valdi global-initializer trace exposes guarded global-load patterns (byte loads followed by conditional branches before global pointer loads). This is useful control-flow evidence, but it does not by itself identify the concrete Swift/Objective-C types behind those globals or prove that a missing-framework symbol is touched during launch.

“Resolved to text” means the initializer pointer lands in executable text; it does not mean its semantic behavior or downstream call graph is fully understood.

## Loader-risk implications

1. **iOS 15:** The main executable itself has 315 strong AppIntents bind sites. ChatGPT.framework also has strong AppIntents and ActivityKit imports. These cannot be fixed merely by lowering `MinimumOSVersion` or by weak-linking unrelated libraries. The executable and framework need an availability-safe design that avoids resolving/using unavailable symbols before the relevant feature gate.
2. **iOS 16.2:** AppIntents and ActivityKit are not the missing-framework blockers in this target map. The immediate unresolved strong dependencies are FinanceKit, MarketplaceKit, and libswiftObservation in ChatGPT.framework / OpenAIXPlat.framework.
3. **Observation:** The 207 ChatGPT.framework bind sites and 8 OpenAIXPlat bind sites are concrete evidence of broad linkage. A shim that only exports a few guessed symbol names would be unsafe: Swift metadata accessors, protocol descriptors, generic constraints, and runtime conformance behavior may also be involved.
4. **Initializers:** 33 resolved initializer entries across the two frameworks require semantic classification. Do not assume that deleting or bypassing all initializer entries is safe.

## Next engineering work

- Decode the 7 ChatGPT.framework and 26 OpenAIXPlat initializer functions into bounded per-function control-flow summaries and identify their direct/indirect calls.
- Trace the AppIntents symbols in the main executable back to concrete function bodies and determine which are metadata/protocol references versus executable calls.
- For FinanceKit and MarketplaceKit, identify every call site and any Swift async resume/thunk/metadata dependencies before proposing feature-gating.
- For Observation, map all 207/8 bind sites to the importing image's text/data references and distinguish direct call instructions, metadata/protocol references, and retained-but-unreferenced slots.
- Only after these maps are stable, design a target-specific compatibility patch. Do not generate a release IPA until ABI and initializer safety have been reviewed.

## Completion status

- Static baseline and import inventory: completed.
- Run 87 full IPA trace and loader-risk/import audit: completed successfully.
- Initializer address resolution: completed (33/33 resolved to text).
- Semantic call-path attribution: incomplete.
- ABI-safe compatibility patch: not implemented.
- Modified IPA build/signing: not started.
- iOS 15 / iOS 16.2 installation, cold launch, and feature testing: not performed.

**Device-verified compatibility remains 0% for iOS 15 and 0% for iOS 16.2.** Static audit completion must not be reported as runtime compatibility.
