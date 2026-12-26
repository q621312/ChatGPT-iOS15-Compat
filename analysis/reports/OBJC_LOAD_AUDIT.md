# Objective-C Non-Lazy Class, +load, and Initializer Audit

**Baseline:** user-supplied ChatGPT iOS 1.2026.342 decrypted IPA, inspected locally. The IPA remains private and is not included in this repository.  
**Images:** `ChatGPT.framework/ChatGPT` (core framework), `OpenAIXPlat.framework/OpenAIXPlat`, and the small main-app executable `ChatGPT`.  
**Method:** decode arm64 `DYLD_CHAINED_PTR_64_OFFSET` Objective-C metadata; resolve non-lazy class names, metaclass method lists and `+load` IMPs; obtain exact function boundaries from `LC_FUNCTION_STARTS`; extract only target function bytes into temporary minimal Mach-O slices for `llvm-objdump` disassembly.  
**Boundary:** static analysis only. No app execution, iOS 15/16 device test, or dyld failure reproduction.

## 0. Correction to the previous report

The five Sentry/ODC non-lazy classes previously labelled as belonging to the **main executable** are actually in **ChatGPT.framework/ChatGPT**, the 228 MiB core framework. The main app executable is only about 1.1 MiB, has an 11-slot `__objc_classlist`, and has no `__objc_nlclslist` section. Its class-list metadata must not be confused with the core framework's 5-slot `__objc_nlclslist`.

The corrected count is therefore:

- `ChatGPT.framework/ChatGPT`: 5 non-lazy classes with `+load`.
- `OpenAIXPlat.framework/OpenAIXPlat`: 18 non-lazy classes with `+load`.
- Main `ChatGPT` executable: no `__objc_nlclslist` section in this inspected build.

This corrects the image attribution; the 23 class names and resolved IMP addresses themselves remain tied to the two framework images.

## 1. Resolved non-lazy classes

### ChatGPT.framework/ChatGPT: 5 classes

| Class | +load IMP | Function size |
|---|---:|---:|
| `SentryCrashDefaultMachineContextWrapper` | `0x09757d40` | 36 bytes |
| `SentryAppStartTrackerHelper` | `0x0976049c` | 176 bytes |
| `SentrySDKInternal` | `0x09782b34` | 12 bytes |
| `SentrySysctlObjC` | `0x097a6140` | 76 bytes |
| `ODCConversionService` | `0x09aeb640` | 84 bytes |

The `SentrySDKInternal` class-method list contains 77 selectors, including `load`, `initialize`, `startWithOptions:`, `installIntegrations`, `startSession`, `endSession`, and `startProfiler`. Selector presence does not prove when each method is invoked.

### OpenAIXPlat: 18 classes

| Class | +load IMP | Initial implementation category |
|---|---:|---|
| `SCValdiDrawingModuleFactory` | `0x0001b2e0` | Tail-branches to `_SCValdiModuleFactoryRegisterWithClass` |
| `OAIAddressAutocompleteNativeAddressAutocompleteModuleFactoryImpl` | `0x0001c790` | Same module-factory registration path |
| `ValdiLottieAnimatedImageView` | `0x0004d830` | Calls `_objc_opt_class`, then `_SCValdiRegisterViewClassReplacement` |
| `ValdiLottieNativeLottieModuleFactoryImpl` | `0x0004f868` | Module-factory registration path |
| `ValdiFilePreviewFactoryModuleFactoryImpl` | `0x00087b10` | Module-factory registration path |
| `ValdiGlassPillPickerFactoryModuleFactoryImpl` | `0x00087c38` | Module-factory registration path |
| `ValdiNativeListFactoryModuleFactoryImpl` | `0x00087d28` | Module-factory registration path |
| `ValdiAudioPlayerNativeAudioPlayerModuleFactoryImpl` | `0x0012b158` | Module-factory registration path |
| `OAIChatGPTApplicationNativeChatGPTApplicationModuleFactoryImpl` | `0x0012b284` | Module-factory registration path |
| `SCCValdiOctaneTypesConverterRegistration` | `0x0016ef18` | Passes a static registration descriptor to a shared helper |
| `ValdiMobileFileSaverNativeMobileFileSaverModuleFactoryImpl` | `0x0016fc90` | Module-factory registration path |
| `SCValdiPlatformAlertNativePlatformAlertModuleFactoryImpl` | `0x00193ed4` | Module-factory registration path |
| `SCValdiPlatformBrowserNativePlatformBrowserModuleFactoryImpl` | `0x00194484` | Module-factory registration path |
| `OAIValdiFilePickerNativeFilePickerModuleFactoryImpl` | `0x0019e34c` | Module-factory registration path |
| `OAIValdiLocationServiceNativeLocationServiceModuleFactoryImpl` | `0x001a3048` | Module-factory registration path |
| `OAIValdiIOSNativeVoiceServiceModuleFactory` | `0x001a8ce8` | Module-factory registration path |
| `SCValdiWebViewNativeModuleFactory` | `0x001ee4b0` | Module-factory registration path |
| `SCCBridgeObservablesTypesConverterRegistration` | `0x0084f380` | Passes a static registration descriptor to a shared helper |

All resolved IMPs fall inside their respective image's `__TEXT,__text` range.

## 2. ChatGPT.framework +load instruction findings

The five framework methods were disassembled individually:

- `SentryCrashDefaultMachineContextWrapper +load` is 36 bytes. It calls two internal helpers, stores the returned value into a global slot, and returns.
- `SentryAppStartTrackerHelper +load` is 176 bytes. It performs several helper calls, updates a global pointer, and stores a byte result. The exact semantic purpose of the helper calls is not yet established.
- `SentrySDKInternal +load` is a 12-byte tail-branch stub: it loads a global object pointer and branches to an internal helper at `0x9c20b20`. The helper's call graph remains to be resolved.
- `SentrySysctlObjC +load` is 76 bytes. It obtains/replaces a global object, invokes a helper with a constant address, stores the returned object, and returns.
- `ODCConversionService +load` is 84 bytes. It obtains/replaces a global object and then invokes a function pointer loaded indirectly from a global slot. That indirect target must be resolved before assigning a semantic label.

These are concrete early class-load actions, but none of the inspected stubs alone demonstrates a call to a missing iOS 17/18 framework API.

## 3. OpenAIXPlat +load instruction findings

The 15 module-factory classes listed above have small `+load` implementations that tail-branch directly to `_SCValdiModuleFactoryRegisterWithClass` (reported symbol address `0x8abb34`). The inspected helper constructs a stack block and calls `_SCValdiModuleFactoryRegisterWithBlock`. This is evidence of eager Valdi module-factory registration during Objective-C class loading.

`ValdiLottieAnimatedImageView +load` obtains the view class using `_objc_opt_class` and tail-branches to `_SCValdiRegisterViewClassReplacement`.

The two converter-registration classes load static descriptor addresses and branch to a shared helper at `0xda144`. The callback code associated with the Octane registration references `SCValdiBridgeSignal`, `SCValdiBridgeWritableSignal`, `makeSignalConverter@valdi_octane/src/NativeSignalConverter`, and `makeWritableSignalConverter@valdi_octane/src/NativeSignalConverter`.

The inspected stubs show registration work. This narrow trace did not reveal direct calls from those stubs to AppIntents, ActivityKit, Observation, FinanceKit, or MarketplaceKit. That is not proof those APIs are absent from later factory callbacks or other startup paths.

## 4. Seven ChatGPT.framework static initializer targets

The framework's `__TEXT,__init_offsets` contains seven entries. Using `LC_FUNCTION_STARTS`, each target was confirmed as an exact function start and its size was measured.

| Target | Function size | Observed code shape |
|---|---:|---|
| `0x976e554` | 64 bytes | Calls shared setup helper, then passes two data addresses to common registration helper `0x9bf25f8` |
| `0x9778970` | 64 bytes | Same call pattern with different data addresses |
| `0x978fc84` | 64 bytes | Same call pattern with different data addresses |
| `0x97a610c` | 52 bytes | Loads/replaces a global object and calls a helper |
| `0x9ad0aa8` | 168 bytes | Indirect helper call; allocates a 0x1510-byte stack buffer; copies 0x1500 bytes into it; copies 0x70 bytes to a global buffer; calls common registration helper |
| `0x9ad0b50` | 68 bytes | Calls an allocation/setup helper and the common registration helper |
| `0x9ad0b94` | 36 bytes | Loads a floating-point constant, calls a helper, and stores the returned value in a global slot |

The first three initializers share a recognizable registration pattern. The exact registered types and semantic names have not yet been established, so this report does not assign them speculative labels. The large initializer at `0x9ad0aa8` includes a sizable stack buffer and data-copy sequence; it warrants follow-up to identify the source data and registration callback.

## 5. Compatibility interpretation

1. There are 23 resolved non-lazy `+load` methods across the two frameworks, not the main app executable.
2. OpenAIXPlat eagerly registers native module factories before ordinary app lifecycle callbacks. Module registration must be distinguished from later module instantiation and API invocation.
3. ChatGPT.framework has seven static initializer entries with concrete function bodies. Their presence is not itself evidence of an OS-version blocker.
4. The main executable has no `__objc_nlclslist` in this build. Do not infer that the framework's class-load work belongs to the app executable.
5. Do not delete `__objc_nlclslist` entries, strip `+load`, or suppress factory registration as a compatibility workaround. That could silently remove required native modules.
6. A launch blocker still requires evidence of a missing strong symbol, an unguarded unavailable API call, an incompatible runtime assumption, or a reproduced launch failure.

## 6. Reproduction tools

Resolve the non-lazy class names and `+load` IMPs:

```sh
python3 scripts/audit_objc_load_methods.py /path/to/ChatGPT.framework/ChatGPT
python3 scripts/audit_objc_load_methods.py /path/to/OpenAIXPlat
```

Disassemble only selected functions, without making `llvm-objdump` scan the entire large framework for each target:

```sh
python3 scripts/disassemble_macho_functions.py /path/to/ChatGPT.framework/ChatGPT 0x9757d40 0x976049c 0x9782b34 0x97a6140 0x9aeb640
python3 scripts/disassemble_macho_functions.py /path/to/ChatGPT.framework/ChatGPT 0x976e554 0x9778970 0x978fc84 0x97a610c 0x9ad0aa8 0x9ad0b50 0x9ad0b94
```

The disassembler requires a thin little-endian arm64 Mach-O and `llvm-objdump`. It reads `LC_FUNCTION_STARTS`, extracts only exact function-start ranges from `__TEXT`, and disassembles temporary minimal Mach-O slices. It does not alter the source binary.

## 7. Follow-up resolution of Objective-C stubs and imported symbols

The framework's short branch stubs were decoded through their chained-fixup import slots and Objective-C selector references. This resolves several calls that initially looked like opaque internal helper addresses:

| Stub address | Resolved target |
|---|---|
| `0x9bf37c8` | `_pthread_self` |
| `0x9bf375c` | `_pthread_mach_thread_np` |
| `0x9bf33fc` | `_objc_retainAutoreleasedReturnValue` |
| `0x9bf32e8` | `_objc_release` |
| `0x9bf31bc` | `_objc_autoreleasePoolPush` |
| `0x9bf31b0` | `_objc_autoreleasePoolPop` |
| `0x9bf25f8` | `___cxa_atexit` |
| `0x9bf3090` | `_memcpy` |
| `0x9bf26e8` | `___stack_chk_fail` |
| `0x9bf2100` | C++ `std::__1::basic_string<...>::__init(unsigned long, char)` |
| `0x9bf285c` | `_asin` |

The Objective-C message stubs used by Sentry class-load methods resolve to these selectors:

- `0x9bfe1a0`: `date`
- `0x9c10340`: `processInfo`
- `0x9c00980`: `environment`
- `0x9c0dd20`: `objectForKeyedSubscript:`
- `0x9c09580`: `isEqualToString:`
- `0x9c02ba0`: `getAbsoluteTime`
- `0x9c20b20`: `startLaunchProfile`

Updated interpretation of the five framework `+load` methods:

1. `SentryCrashDefaultMachineContextWrapper +load` calls `pthread_self` and `pthread_mach_thread_np`, then stores the result in a global slot.
2. `SentryAppStartTrackerHelper +load` queries the current date and process information/environment, performs a keyed lookup and string comparison, and retains/releases Objective-C return values. This is consistent with collecting launch/environment context, but the exact high-level Sentry intent is not proven by the call sequence alone.
3. `SentrySDKInternal +load` dispatches the Objective-C selector `startLaunchProfile` on the loaded global object.
4. `SentrySysctlObjC +load` obtains a date object, updates a global object slot, then dispatches `getAbsoluteTime`.
5. `ODCConversionService +load` obtains a date object, updates a global object slot, and releases the previous value through `_objc_release`.

The seven static initializer functions also resolve to a clearer runtime pattern:

- The first three call `_objc_autoreleasePoolPush`, register a destructor with `___cxa_atexit`, then call `_objc_autoreleasePoolPop`. These are C++/Objective-C static-object lifetime registrations, not direct calls to the newer Apple frameworks identified in the dylib inventory.
- The fourth obtains an Objective-C date object, retains the autoreleased result, swaps a global object pointer, and releases the previous object.
- The fifth calls a C++ `basic_string` initializer through an imported function pointer, uses `_memcpy` to copy a 0x1500-byte region, copies a 0x70-byte structure into global storage, and registers cleanup with `___cxa_atexit`.
- The sixth calls the C++ `basic_string` initializer and registers cleanup with `___cxa_atexit`.
- The seventh calls `_asin` on a stored floating-point constant and writes the result into a global slot.

These resolved imports and selectors make the initializer behavior more concrete. They still do not prove that the code is compatible with iOS 15/16, but they do not show an obvious direct dependency on AppIntents, ActivityKit, Observation, FinanceKit, or MarketplaceKit either.


### Additional receiver-class resolution for Sentry launch profiling

The global receiver loaded by `SentrySDKInternal +load` resolves to an instance whose Objective-C class is the Swift-mangled class `_TtC6Sentry21SentryLaunchProfiling` (demangled form: `Sentry.SentryLaunchProfiling`). Its instance method list includes:

| Selector | IMP |
|---|---:|
| `isTracingAppLaunch` | `0x098a6c3c` |
| `setIsTracingAppLaunch:` | `0x098a6ccc` |
| `launchTracer` | `0x098a6c3c` |
| `startLaunchProfile` | `0x098a6f44` |
| `stopAndDiscardLaunchProfileTracerWithHub:` | `0x098a6fc0` |
| `configureLaunchProfilingForNextLaunchWithOptions:` | `0x098a7b0c` |

The exact `startLaunchProfile` implementation is 20 bytes and calls an internal helper at `0x98a6ef0` before returning. The class identity makes the intent of the dispatch much clearer: the class-load hook starts Sentry launch profiling. The helper call graph is still open; no assumption is made here about whether profiling is enabled or whether it invokes newer OS APIs.

## 8. Next trace targets

1. Resolve the implementation behind `SentrySDKInternal +load`'s `startLaunchProfile` selector and inspect the indirect callback used by the ODC conversion service.
2. Identify the type/descriptor data passed to the shared `___cxa_atexit` registrations and the copied static data in initializer `0x9ad0aa8`.
3. Correlate these concrete early initialization paths with the Observation/AppIntents startup plugin factories and determine whether those factories are instantiated unconditionally or behind availability/capability gates.
4. Keep the IPA private. Commit only analysis scripts and sanitized findings.
