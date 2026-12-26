# Release IPA Startup Trace — Run #1

**Input:** GitHub Release asset `v1.0.0/ChatGPT_1.2026.342.ipa`  
**Pinned SHA-256:** `cee7a761ba17d570b27a7551db10a3e1e37803cd7c06a84c573bdd47d871b286`  
**Workflow:** [Trace startup paths from pinned Release IPA, run #1](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/51923181418)  
**Result:** success. The 187 MiB asset downloaded, checksum verification passed, scripts compiled, static trace completed, and the temporary IPA was removed. No binary or full disassembly artifact was uploaded.

## 1. Reconfirmed metadata

| Image | Initializer entries | Non-lazy Objective-C class slots |
|---|---:|---:|
| Main `ChatGPT` executable | 0 recognized | absent |
| `ChatGPT.framework/ChatGPT` | 7 | 5 |
| `OpenAIXPlat.framework/OpenAIXPlat` | 26 | 18 |

These are metadata counts, not counts of startup calls executed.

## 2. Core framework findings

The five non-lazy `+load` implementations resolve to:

- `SentryCrashDefaultMachineContextWrapper`
- `SentryAppStartTrackerHelper`
- `SentrySDKInternal`
- `SentrySysctlObjC`
- `ODCConversionService`

### Sentry launch profiling

The `SentrySDKInternal +load` path sends `startLaunchProfile` to the Sentry launch-profiling receiver. The Objective-C implementation at `0x98a6f44` calls helper `0x98a6ef0`.

The helper's first-pass disassembly shows:
- object/field loads at offsets `0x2c0` and `0x5f0`;
- a conditional branch;
- direct calls to `0x7c674f4` and `0x98a67dc`;
- control-flow through shared stubs at `0x9bf40bc` and `0x9bf4098`.

The current trace does not yet resolve the object layout or prove whether this path is disabled, guarded, or invoked on every launch. It is a concrete next target, not yet an iOS 15/16 blocker.

### ODCConversionService

Its `+load` implementation at `0x9aeb640` obtains a date object and retains an object, then loads a function pointer from an object field at offset `0x470` and calls it indirectly (`blr x8`). The receiver and field provenance are not resolved by this pass. The next pass traces the field's owning object, its initializer, and the indirect target before assigning semantics.

### Seven core `__init_offsets` entries

The disassembly reconfirms:
- Three entries are short autorelease-pool / `__cxa_atexit` cleanup-registration sequences.
- One entry retains/replaces/releases a date-related global object.
- One entry performs an indirect helper call, copies data into global storage, and registers cleanup.
- One entry initializes a C++ string and registers cleanup.
- One entry calls `asin` and stores a floating-point result.

No direct call to AppIntents, ActivityKit, Observation, FinanceKit, or MarketplaceKit was identified in these seven initializer snippets. This does not rule out indirect or later startup use.

## 3. OpenAIXPlat findings

All 18 non-lazy `+load` IMPs resolve to named classes. The list includes:
- native Valdi module factories for drawing, address autocomplete, file preview, glass pill picker, native list, audio player, ChatGPT application, file saver, platform alert, platform browser, file picker, location service, voice service, and WebView;
- `ValdiLottieAnimatedImageView`;
- `SCCValdiOctaneTypesConverterRegistration`;
- `SCCBridgeObservablesTypesConverterRegistration`.

The initializer stubs repeatedly call shared internal helpers (including `0xd93b4`, `0xa9ee2c`, `0xa9ef04`, and `0xa9e694`) and several use indirect calls through registers. This is consistent with registration/initialization scaffolding, but the helper semantics and registration descriptors still need resolution. No evidence from this first pass maps those helpers directly to the unavailable OS frameworks.

## 4. Strong dyld dependencies remain a separate risk

The core framework's strong-linked compatibility-sensitive frameworks are still:

- AppIntents
- ActivityKit
- FinanceKit
- MarketplaceKit
- Observation

OpenAIXPlat strongly links Observation.

These load commands are a loader-compatibility concern for older iOS versions, but the static trace has not established which exact missing install name causes dyld termination on iOS 15 or 16, nor whether the dependency is weakly re-exported/otherwise provided by the target OS. A successful analysis workflow is not evidence that the app launches on those OS versions.

## 5. Next trace pass

The follow-up workflow expands the target set to include:
1. Sentry helper direct callees;
2. ODC's indirect-call context and relevant callees;
3. all 18 OpenAIXPlat non-lazy `+load` implementations;
4. shared Valdi initializer helpers and their direct call targets.

The follow-up remains static and read-only. Its output will be used to decide which startup paths need deeper import/fixup resolution and which are ordinary module registrations.
