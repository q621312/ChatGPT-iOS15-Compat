# Encore Lite -> ChatGPT compatibility-layer bridge (2026-12-30)

## Executive finding

Encore Lite has moved beyond a generic minimum-OS bypass. Its documented design combines:

1. **Provider-exact Mach-O import rewriting.** It inspects two-level namespace imports and redirects only symbols the compatibility library actually exports. A missing framework load command is made weak only when its imports have been handled separately. Rewriting is performed on decrypted binaries and includes all Mach-O images in the bundle.
2. **Call-site-sensitive fallback policy.** Its documented zero-return fallback is restricted to ordinary functions in a small core-framework allowlist, and only where an import is called through a stub, is not also read as data, and is not part of a type/feature-presence test. Feature frameworks such as AppIntents are not blindly filled.
3. **Real runtime backports.** Observation is not treated as a bag of empty symbols: the project describes graph invalidation and hosting-view refresh work. It also distinguishes Swift metadata, protocol witness, async ABI and Objective-C selector compatibility from ordinary C-call stubs.
4. **Platform-specific packaging.** iOS 15 has its own system declarations, runtime additions, Swift overlays, inert modules for unavailable feature frameworks and a separate build/test path.
5. **Transactional deployment.** It keeps original app files, verifies deployed hashes and supports restoring the unmodified bundle.

The README and \`docs/IOS15.md\` now explicitly claim iOS 15 support and report tests on an iPhone 6s (A9) with iOS 15.8.8. This is useful evidence that the architecture can target the user's older device class, not evidence that our specific ChatGPT IPA is already compatible.

## How it changes our implementation strategy

The existing ChatGPT analysis already gives us the inputs Encore's architecture needs: provider-level import inventories, exact slot/reference counts, framework xrefs, function/caller correlations, initializer disassembly, BL/BLR analysis, callback-flow patterns and CFG reaching definitions.

The next stage must join those static facts to a per-import disposition table:

- redirect to a real backport only when its exact ABI and exported symbol are verified;
- keep native imports native when the target OS provides the symbol;
- isolate optional feature frameworks rather than making arbitrary calls return zero;
- use a real runtime backport for Observation and Swift/metadata semantics;
- leave unresolved imports as explicit blockers until their callers and data-vs-call use are understood.

The new machine-readable policy lives in \`compat/compatibility-policy.json\`. The validator in \`scripts/validate_compatibility_policy.py\` is a fail-closed guard for future rewriter work. It is intentionally not a Mach-O mutator.

## ChatGPT-specific disposition

| Dependency | iOS 15 | iOS 16.2 | Current evidence and safe direction |
|---|---|---|---|
| AppIntents | Framework absent | Framework exists; individual API levels still unverified | Main executable: 99 references / 49 slots, plus broad feature families. On iOS 15, isolate the full intent feature surface before considering an inert module. |
| ActivityKit | Framework absent | Framework exists; individual API levels still unverified | 55 references / 16 slots. iOS 15 can at most expose an explicitly unavailable Live Activities surface after call-path isolation. |
| FinanceKit | Framework absent | Framework absent | 13 references / 10 slots. Three function contexts contain FinanceKit-related direct calls; two return-bit tests are visible. The guard meaning and complete reachability are not yet proven. |
| MarketplaceKit | Framework absent | Framework absent | 6 references / 6 slots. Exact symbol semantics and receipt/environment consumers still need analysis. |
| libswiftObservation | Runtime library absent | Runtime library absent | 2 framework references / 1 slot; separately reported 207 bind sites. Requires a real runtime backport and view invalidation validation, not empty stubs. |

### FinanceKit is the first targeted feature-gate candidate, not yet a safe patch

Encore documents a narrowly scoped approach for FinanceKit: represent the newer financial-data case as unavailable and have the availability query fail closed, so the app does not proceed into unsupported bank-data operations. Its iOS 17 implementation is specifically tied to the financial-data case added later; it is not a drop-in binary for our iOS 15/16 target.

Our own analysis finds:
- \`0x78eda2c\` calls the FinanceKit-related target at \`0x78edb88\`, then tests \`w0\` at \`0x78edb8c\`;
- \`0x78edccc\` calls the same target at \`0x78edce0\`, then tests \`w0\` at \`0x78edce4\`;
- \`0x78edf5c\` has another FinanceKit-related direct call at \`0x78edfe8\` and a separate call to \`0x78ee090\`.

These observations nominate a guard path. They do not yet prove that the tested bit is an availability result or that all FinanceKit consumers are dominated by the guard. Before implementing a shim, map the exact imported symbol names to each call target, inspect all callers and metadata/data references, and prove the guarded region does not escape through another path.

## Implementation order

1. **Policy and safety gate (started in this branch).** Record every missing dependency, target-OS availability, evidence and allowed strategy. Fail CI on unsafe blanket stubs or unproven inert modules.
2. **Exact symbol disposition.** For each Mach-O image, map \`(provider, symbol, weak flag, import format, slot use, metadata/data use, callers)\` to one disposition. Do not treat symbol counts as API call counts.
3. **Smallest real shim.** FinanceKit is the first candidate only after its guard is proven. Observation requires a separate runtime implementation track.
4. **Mach-O rewriter.** Add the compatibility load command and change only provider ordinals that point to verified exports. Keep the original weak bit unless a symbol-specific ABI review justifies a change. Support only formats that are fully parsed and tested.
5. **Bundle transaction.** Rewrite a working copy, sign nested bundles bottom-up, verify hashes, retain a pristine rollback archive and never deploy on a partial failure.
6. **Device proof.** On iPhone 6s/iOS 15.8.8 and iPhone 12 mini/iOS 16.2, test cold launch, login, streaming, conversation, keyboard, background/foreground, widgets/extensions and crash logs. A successful launch is not full feature compatibility.

## License boundary

Encore Lite is GPL-3.0. This branch records architectural findings and independently authored policy/validation code; it does not copy Encore Lite source files. Any future source-level adaptation or code reuse must first resolve GPL-3.0 obligations and preserve required notices and license terms.

## Status boundary

This branch starts compatibility-layer engineering with an executable policy validator and regression tests. It does **not** yet contain a Mach-O rewriter, a ChatGPT shim dylib, a patched IPA or a device-tested build. Device-verified compatibility remains 0% for iOS 15 and 0% for iOS 16.2 until a modified IPA is installed and exercised on the respective device.
