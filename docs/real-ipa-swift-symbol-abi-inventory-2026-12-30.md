# Original ChatGPT 1.2026.342 IPA: Swift import ABI inventory

Date: 2026-12-30

## Scope and method

- Input IPA SHA-256: `cee7a761ba17d570b27a7551db10a3e1e37803cd7c06a84c573bdd47d871b286`.
- Source: the read-only, policy-linked fixup-slot inventory produced by the GitHub Actions audit of the v1.0.0 release IPA.
- Selected 553 unique Swift-mangled import symbols from five missing or version-sensitive providers and ran each through `swift-demangle`.
- Counts below classify the demangled name shape. They do not establish runtime reachability, exact ABI layout, symbol availability on a target OS, or safe replacement semantics.

## Import surface

| Provider | Unique symbols |
|---|---:|
| AppIntents | 379 |
| FinanceKit | 89 |
| ActivityKit | 68 |
| libswiftObservation | 9 |
| MarketplaceKit | 8 |
| **Total** | **553** |

The five providers account for 1,084 imported fixup slots: 160 weak-import slots and 924 strong-import slots. The slot inventory records concrete file offsets and VM addresses; it is not an instruction-reference or runtime-call count.

## Demangled ABI-family classification

| Demangled name family | Symbols |
|---|---:|
| Protocol / conformance metadata | 142 |
| Enum / static values | 109 |
| Type metadata | 103 |
| Initializers | 49 |
| Getters / setters | 46 |
| Functions / other | 44 |
| Async entrypoints | 31 |
| Method / property descriptors | 29 |
| **Total** | **553** |

These counts make a blanket zero-return shim particularly unsafe: 245 symbols are protocol/conformance or type metadata, and another 109 are enum/static values. Such imports are not interchangeable with ordinary C functions. Async entrypoints also require the exact Swift concurrency ABI and correct continuation/error behavior.

## Exact policy coverage

- 10 of the 553 symbols currently have exact symbol-level policy entries; all 10 are FinanceKit symbols and remain unresolved pending ABI and feature-gate evidence.
- 543 symbols still have no exact symbol-level policy disposition.
- The generated fixup-slot inventory authorizes **0** import redirects and **0** stubs.
- No symbol is considered safe to stub solely because `swift-demangle` recognizes its name.

## Target OS implications

| Provider | iOS 15 | iOS 16.2 |
|---|---|---|
| AppIntents | Framework absent | Framework present; per-symbol availability unverified |
| ActivityKit | Framework absent | Framework present; per-symbol availability unverified |
| FinanceKit | Framework absent | Framework absent |
| MarketplaceKit | Framework absent | Framework absent |
| libswiftObservation | Runtime library absent | Runtime library absent |

Framework presence is not proof that every imported symbol is available on that OS. Conversely, framework absence alone does not prove that a feature is launch-critical; caller, registration, extension, and feature-gate paths still need to be established.

## Engineering consequence

1. Keep metadata, conformance, witness, enum/static, and async symbols blocked until their concrete ABI and semantic requirements are proven.
2. For AppIntents and ActivityKit on iOS 15, investigate feature-surface isolation and initialization/registration paths before considering a narrow inert compatibility module.
3. For iOS 16.2, preserve native AppIntents and ActivityKit where available and resolve each symbol's minimum OS version individually.
4. Keep FinanceKit and MarketplaceKit feature paths blocked on both targets until exact call sites and user-visible fallbacks are understood.
5. Implement and verify concrete exports before any import-slot redirection; retain weak-import flags and all chained-fixup/PAC metadata unless a symbol-specific ABI review justifies a change.

## Limitations

- This is a name-family inventory, not a complete Swift ABI audit.
- It does not show whether each imported symbol is reached during launch or on a normal chat path.
- It does not validate Swift metadata layout, protocol witness tables, enum payload/tag layout, async continuation behavior, or Objective-C runtime registration.
- No compatibility dylib was linked, no Mach-O bytes were rewritten, and no modified IPA was signed or installed.
- iOS 15 and iOS 16.2 device validation remains unperformed.

Next step: map the 553 symbol families to exact caller functions and initialization/registration paths, then review the smaller set of ordinary callable functions separately from metadata and async ABI surfaces.