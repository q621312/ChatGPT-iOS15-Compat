# AppIntents import/callsite correlation — 2026-12-30

Source: GitHub Actions run
[52720427326](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52720427326),
commit `13942c7639f3bd602fdc4c30bfcc04f077bf5df4`. The report was generated
from the exact v1.0.0 IPA after SHA-256 verification. The IPA was not modified.

## Measured results

| Metric | iOS 15 target | iOS 16.2 target |
|---|---:|---:|
| AppIntents symbols in provider matrix | 379 | 379 |
| AppIntents fixup/import slots | 589 | 589 |
| Symbols with a direct ARM64 BL-to-stub call found | 0 | 0 |
| Direct BL calls attributed to these symbols | 0 | 0 |

The source callsite scan covered 17 Mach-O images and found 1,005,694 direct
ARM64 BL-to-imported-stub call instructions overall. The AppIntents join
matched exact symbol names and image names against that inventory.

## What this does and does not establish

This is useful negative evidence for one specific dispatch form: the scanner
found no direct ARM64 `BL` callsite attributed to the 379 AppIntents imports.
It does **not** establish that those imports are unused or safe to remove.

The scanner does not resolve indirect `BLR` dispatch, all ADRP/LDR/BR stub
sequences, Swift metadata references, protocol witness tables, reflection,
or runtime-loaded paths. The report explicitly records that runtime
reachability and feature-gate dominance are unproven.

All 379 names remain classified as `unclassified_swift_symbol` in this
provider-level view. Consequently, no AppIntents import redirect or stub is
authorized by this result. In particular, do not infer that disabling a
visible AppIntents feature surface makes the main executable's imports safe.

## Next step

Use `runtime-probe/CompatRuntimeExportProbe.swift` in a diagnostic app on the
physical iOS 15 and iOS 16.2 devices to collect read-only
`dlsym(RTLD_DEFAULT, ...)` export observations. These observations must be
correlated with exact symbol spelling, image ownership, ABI classification,
and callsite evidence. They are not substitutes for runtime execution tracing
or device-level app testing.
