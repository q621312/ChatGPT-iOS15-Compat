# Run 89 initializer call-edge and target loader findings — 2026-12-29

## Reproducibility

- Workflow: [Trace startup paths from pinned Release IPA, run 89](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52481405207)
- Workflow commit: `81d96dc50c47ca49ef805f4f1af0f4e6f56a9a1e`
- Pinned IPA: `ChatGPT_1.2026.342.ipa`
- SHA-256: `cee7a761ba17d570b27a7551db10a3e1e37803cd7c06a84c573bdd47d871b286`
- Result: all workflow steps completed successfully; the downloaded IPA was removed after analysis.
- Artifact: `release-v1-legacy-import-strength`, artifact ID `18127158654` (JSON audit outputs; no IPA binary uploaded).

## New initializer function call-site inventory

The new `scripts/audit_initializer_call_edges.py` ran against the pinned IPA. It found and disassembled all 33 resolved initializer functions:

| Image | Initializer functions | Disassembled | Direct BL call sites | Indirect BLR call sites |
|---|---:|---:|---:|---:|
| Main executable | 0 | 0 | 0 | 0 |
| ChatGPT.framework (core) | 7 | 7 | 16 | 6 |
| OpenAIXPlat.framework (platform) | 26 | 26 | 87 | 21 |
| **Total** | **33** | **33** | **103** | **27** |

All 33 function bodies were bounded and disassembled by the current function-start map. The call-site inventory is not a complete interprocedural call graph: BL targets can be linker stubs or local thunks; BLR targets are indirect and their runtime values are not resolved by this pass. It does not prove that any call reaches an unavailable framework or that an initializer is executed in a particular launch scenario.

## Target-specific loader-risk graph

The run's loader graph identified:

- **12 affected iOS binaries for iOS 15**, with strong imports of frameworks/dylibs absent from the iOS 15 availability map.
- **9 affected iOS binaries for iOS 16.2**, with strong imports absent from the iOS 16.2 availability map.
- The app's main executable reports `MinimumOSVersion: 18.0`; embedded extensions and frameworks also carry target-version metadata that must be audited individually before changing bundle metadata.

The important distinction remains:
- AppIntents and ActivityKit are flagged as missing for iOS 15, not iOS 16.2.
- FinanceKit, MarketplaceKit, and libswiftObservation are flagged as missing for both iOS 15 and iOS 16.2.
- The main executable and multiple embedded extensions contain strong Observation/AppIntents imports. Compatibility work therefore cannot be limited to the two principal frameworks.

## New engineering conclusions

1. The 33 initializer bodies are now disassembled, but their 130 call sites (103 direct plus 27 indirect) still need symbol attribution and callee classification.
2. The loader graph expands the scope beyond the main app executable and two principal frameworks: extensions and additional embedded frameworks also have target-specific strong imports.
3. The safest next unit of work is an image-by-image dependency disposition matrix: keep (available), isolate behind a real availability boundary, remove the dependent extension from the legacy package, or replace a dependency with an ABI-compatible implementation. Each choice needs proof at the binary and bundle level.
4. No broad weak-link conversion, fabricated Swift runtime shim, or blanket initializer bypass is justified by this evidence.

## Machine-readable coverage summary

The call-edge audit JSON now includes per-image and aggregate counts for initializer coverage, unresolved entries, direct BL sites, and indirect BLR sites. Regression tests verify that unresolved entries do not contribute fabricated call-site counts. The static CI run for this reporting enhancement is tracked separately from the pinned-IPA trace run.

## Completion status

- Pinned IPA verification and loader graph: completed.
- Strong/weak import inventory: completed for this audit pass.
- Initializer entry resolution: 33/33.
- Initializer function disassembly and BL/BLR inventory: 33/33 functions; 103 direct and 27 indirect call sites inventoried.
- Callee symbol attribution and unavailable-framework reachability: incomplete.
- ABI-safe patch: not implemented.
- Modified IPA packaging/signing: not started.
- iOS 15 and iOS 16.2 device installation/cold-launch/feature validation: not performed.

**Device-verified compatibility remains 0% on iOS 15 and 0% on iOS 16.2.** This report is static binary evidence, not a compatibility release.
