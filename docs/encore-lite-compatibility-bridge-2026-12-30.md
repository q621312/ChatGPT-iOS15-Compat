# Encore Lite -> ChatGPT compatibility-layer bridge (2026-12-30)

## Executive finding

Encore Lite has moved beyond a generic minimum-OS bypass. Its documented design combines:

1. **Provider-exact Mach-O import rewriting.** It inspects two-level namespace imports and redirects only symbols the compatibility library actually exports. A missing framework load command is made weak only when its imports have been handled separately. Rewriting is performed on decrypted binaries and includes all Mach-O images in the bundle.
2. **Call-site-sensitive fallback policy.** Its documented zero-return fallback is restricted to ordinary functions in a small core-framework allowlist, and only where an import is called through a stub, is not also read as data, and is not part of a type/feature-presence test. Feature frameworks such as AppIntents are not blindly filled.
3. **Real runtime backports.** Observation is not treated as a bag of empty symbols: the project describes graph invalidation and hosting-view refresh work. It also distinguishes Swift metadata, protocol witness, async ABI and Objective-C selector compatibility from ordinary C-call stubs.
4. **Platform-specific packaging.** iOS 15 has its own system declarations, runtime additions, Swift overlays, inert modules for unavailable feature frameworks and a separate build/test path.
5. **Transactional deployment.** It keeps original app files, verifies deployed hashes and supports restoring the unmodified bundle.

The README and `docs/IOS15.md` now explicitly claim iOS 15 support and report tests on an iPhone 6s (A9) with iOS 15.8.8. This is useful evidence that the architecture can target the user's older device class, not evidence that our specific ChatGPT IPA is already compatible.

## How it changes our implementation strategy

The existing ChatGPT analysis already gives us the inputs Encore's architecture needs: provider-level import inventories, exact slot/reference counts, framework xrefs, function/caller correlations, initializer disassembly, BL/BLR analysis, callback-flow patterns and CFG reaching definitions.

The next stage must join those static facts to a per-import disposition table:

- redirect to a real backport only when its exact ABI and exported symbol are verified;
- keep native imports native when the target OS provides the symbol;
- isolate optional feature frameworks rather than making arbitrary calls return zero;
- use a real runtime backport for Observation and Swift/metadata semantics;
- leave unresolved imports as explicit blockers until their callers and data-vs-call use are understood.

The new machine-readable policy lives in `compat/compatibility-policy.json`. The validator in `scripts/validate_compatibility_policy.py` is a fail-closed guard for future rewriter work. It is intentionally not a Mach-O mutator.

## ChatGPT-specific disposition

| Dependency | iOS 15 | iOS 16.2 | Current evidence and safe direction |
|---|---|---|---|
| AppIntents | Framework absent | Framework exists; individual API levels still unverified | Main executable: 99 references / 49 slots, plus broad feature families. On iOS 15, isolate the full intent feature surface before considering an inert module. |
| ActivityKit | Framework absent | Framework exists; individual API levels still unverified | 55 references / 16 slots. iOS 15 can at most expose an explicitly unavailable Live Activities surface after call-path isolation. |
| FinanceKit | Framework absent | Framework absent | 13 references / 10 slots. Three function contexts contain FinanceKit-related direct calls; two return-bit tests are visible. The guard meaning and complete reachability are not yet proven. |
| MarketplaceKit | Framework absent | Framework absent | 6 references / 6 slots. Exact symbol semantics and receipt/environment consumers still need analysis. |
| libswiftObservation | Runtime library absent | Runtime library absent | 2 framework references / 1 slot; separately reported 207 bind sites. Requires a real runtime backport and view invalidation validation, not empty stubs. |

### FinanceKit: exact symbols invalidate a direct copy of Encore's availability shortcut

The Run #208 xref artifact resolves the FinanceKit surface to **10 unique imported symbols, 13 instruction references and 10 slots**. The imported symbols are:

- Enum/static values: `FinanceStore.UpdateFrequency.hourly`; `FinanceStore.BackgroundDataType.transactions`, `accountBalances`, `accounts`; `FinanceStore.DataType.financialData`.
- Async entrypoints: `FinanceStore.authorizationStatus()` and `FinanceStore.requestAuthorization()`.
- Authorization enum cases: `authorized`, `notDetermined`, and `denied`.

Crucially, the ChatGPT binary does **not** import `FinanceStore.isDataAvailable`. Encore's documented false-`isDataAvailable` shim is therefore not a direct match for this binary and must not be transplanted as if it solved the observed dependency.

The address-level xref grouping is more precise:
- `0x78ee090` contains five FinanceKit enum-case references in one function-start bucket; this is not five separate API calls.
- `0x78ee8b8` references only the `DataType.financialData` case.
- `0x78eea64` references the async `authorizationStatus()` entrypoint.
- `0x78eeb18` references the three `AuthorizationStatus` cases.
- `0x78eed04` references the async `requestAuthorization()` entrypoint.
- `0x78eedb0` references the `authorized` case.
- `0x78ff0ec` references the `DataType.financialData` case.

The earlier CFG findings remain useful: functions `0x78eda2c` and `0x78edccc` call a FinanceKit-attributed target and test the returned `w0` bit, while `0x78edf5c` contains another related direct-call path. But the exact import inventory shows that the candidate replacement must account for async authorization semantics and Swift enum ABI, not just a Boolean availability query.

**Implementation decision:** FinanceKit stays blocked pending async ABI and feature-gate proof. A possible fail-closed authorization result (for example, consistently reporting denied) is only a candidate; first prove the return convention, enum representation, all callers and that no financial-data path executes when authorization is unavailable.


## Run #208 symbol-level inventory

The successful Run #208 artifact (commit `a6ecf2e0978c49a375f6b2c7df3705b9ebc28e64`, artifact `18219948091`) contains the exact import-slot xrefs used by the new inventory builder:

| Provider | References | Slots | Unique symbols |
|---|---:|---:|---:|
| AppIntents (main executable) | 99 | 49 | 49 |
| ActivityKit (ChatGPT.framework) | 55 | 16 | 16 |
| FinanceKit (ChatGPT.framework) | 13 | 10 | 10 |
| MarketplaceKit (ChatGPT.framework) | 6 | 6 | 6 |
| libswiftObservation (ChatGPT.framework) | 2 | 1 | 1 |
| **Total** | **175** | **82** | **82** |

The builder `scripts/build_compat_import_inventory.py` joins each imported symbol to its provider-level policy and records reference addresses, slot addresses, containing function addresses and segments. It validates that hit counts and unique slot counts match the source audit. Its output intentionally leaves every symbol at `requires_symbol_level_abi_and_use_classification`; no xref alone authorizes a stub or rewrite.

Local smoke tests against the Run #208 artifact produced 175 references / 82 slots / 82 unique symbols and passed the repeated-slot and count-consistency checks. The GitHub Actions workflow now includes the inventory regression suite; its remote CI result is not yet confirmed.


## Run #208 Swift demangling: ABI-family classification

I downloaded artifact `18219948091` from Run #208 and ran Apple's `swift-demangle` over all imported Swift symbols. This is the first complete demangled inventory across the five missing providers: **82 distinct symbols, 175 instruction references and 82 import slots**.

| Provider | Async entrypoints | Conformance / witness metadata | Type / opaque metadata | Enum cases / static values |
|---|---:|---:|---:|---:|
| AppIntents | 9 | 17 | 9 | 14 |
| ActivityKit | 3 | 6 | 2 | 5 |
| FinanceKit | 2 | 0 | 0 | 8 |
| MarketplaceKit | 1 | 0 | 0 | 5 |
| Observation | 0 | 0 | 1 | 0 |
| **Total** | **15** | **23** | **12** | **32** |

This matters because the old provider-level inventory hid the actual ABI shape. AppIntents has 26 metadata/conformance imports (17 protocol conformance descriptors and 9 type/opaque metadata entries) alongside 9 async entrypoints. Treating those as ordinary C functions or zero-return stubs would be unsafe. ActivityKit also contains async update/end methods and AsyncSequence/AsyncIterator conformances. MarketplaceKit is mostly distributor enum cases plus an async static current getter. Observation's imported symbol is the `ObservationRegistrar` type metadata accessor; the separate 207 bind-site count remains a distinct metric.

The reusable tool `scripts/demangle_import_symbols.py` now demangles xref artifacts, groups references separately from slots, classifies each symbol into ABI families, and records target-specific framework presence without treating framework presence as proof of individual API availability. Every output row remains `unresolved_blocker`, `abi_review=required`, and `safe_to_stub=false`. It does not decide that a symbol can be rewritten.

### FinanceKit type-name correction

Demangling also exposed an implementation defect in the first Swift source prototype: the class imported by ChatGPT is **`FinanceKit.FinanceStore`**, not `FinanceKit.Store`. The source has been corrected to declare `FinanceStore`, and the contract tests now assert that exact demangled type identity. The async imported methods remain `FinanceFinanceStore.authorizationStatus()` and `FinanceFinanceStore.requestAuthorization()`; both still require compiler-emitted symbol comparison before the shim can be considered linkable.

The local demangling pass validated all 82 inputs and produced the counts above. GitHub Actions Run #14 passed the policy validator, policy tests, import inventory tests, FinanceKit contract tests and the new demangle-classification regression tests:
https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52703091213

## Implementation order

1. **Policy and safety gate (started in this branch).** Record every missing dependency, target-OS availability, evidence and allowed strategy. Fail CI on unsafe blanket stubs or unproven inert modules.
2. **Exact symbol disposition.** For each Mach-O image, map `(provider, symbol, weak flag, import format, slot use, metadata/data use, callers)` to one disposition. Do not treat symbol counts as API call counts.
3. **Smallest real shim.** FinanceKit is the first candidate only after its guard is proven. Observation requires a separate runtime implementation track.
4. **Mach-O rewriter.** Add the compatibility load command and change only provider ordinals that point to verified exports. Keep the original weak bit unless a symbol-specific ABI review justifies a change. Support only formats that are fully parsed and tested.
5. **Bundle transaction.** Rewrite a working copy, sign nested bundles bottom-up, verify hashes, retain a pristine rollback archive and never deploy on a partial failure.
6. **Device proof.** On iPhone 6s/iOS 15.8.8 and iPhone 12 mini/iOS 16.2, test cold launch, login, streaming, conversation, keyboard, background/foreground, widgets/extensions and crash logs. A successful launch is not full feature compatibility.

## License boundary

Encore Lite is GPL-3.0. This branch records architectural findings and independently authored policy/validation code; it does not copy Encore Lite source files. Any future source-level adaptation or code reuse must first resolve GPL-3.0 obligations and preserve required notices and license terms.

## Status boundary

This branch starts compatibility-layer engineering with an executable policy validator and regression tests. It does **not** yet contain a Mach-O rewriter, a ChatGPT shim dylib, a patched IPA or a device-tested build. Device-verified compatibility remains 0% for iOS 15 and 0% for iOS 16.2 until a modified IPA is installed and exercised on the respective device.


## Run #208 direct-caller correlation (additional evidence)

The caller-correlation artifacts were re-aggregated by provider rather than treating all framework references as equivalent. They match every xref-containing function record (92/92 main-executable records and 45/45 framework records); the provider-level results are:

| Provider | Xref-containing functions | Functions with direct BL callers | Direct caller edges |
|---|---:|---:|---:|
| AppIntents | 92 | 34 | 141 |
| ActivityKit | 34 | 14 | 30 |
| FinanceKit | 7 | 3 | 5 |
| MarketplaceKit | 2 | 1 | 1 |
| libswiftObservation | 2 | 0 | 0 |

This narrows the next analysis in several ways:

- **AppIntents is not a single isolated import stub.** Its imported-symbol functions correlate with 141 direct caller edges across 34 functions. The caller list includes several repeated entity-query and foreground-continuation paths. That is evidence of a broad in-app intent implementation surface, but not proof that all those paths execute during normal launch.
- **ActivityKit has 30 direct caller edges across 14 functions.** Some are state/iterator metadata paths and others relate to update/end async entrypoints. This supports isolating the Live Activity surface on iOS 15; it does not justify globally stubbing the framework.
- **FinanceKit has only 5 direct caller edges across 3 functions.** Two xref-containing functions are direct callers of the financial-data enum case target, and the authorization async entrypoints remain import references with no direct BL callers in this artifact. This makes FinanceKit a narrower candidate for call-path and feature-gate analysis, but does not prove the async methods are unused: Swift async thunks and indirect dispatch require separate examination.
- **MarketplaceKit has one direct caller edge**, associated with the AppDistributor enum-value function. Its current direct-call footprint is smaller than AppIntents/ActivityKit, but its enum/static-value ABI still cannot be treated as an ordinary zero-return function.
- **Observation has no direct BL caller edges in these records.** The two references are metadata-accessor imports; absence of direct BL edges is not evidence that the Observation runtime can be removed, because metadata references and Swift runtime registration can be data-driven.

All counts above are static BL caller correlations from Run #208, not dynamic traces. They do not establish entry-point reachability, launch-time execution, branch-condition meaning, or dominance of an OS-availability guard. The machine-readable policy now stores these counts under each dependency's `evidence.caller_analysis`, preserving the caveat with the numbers.
