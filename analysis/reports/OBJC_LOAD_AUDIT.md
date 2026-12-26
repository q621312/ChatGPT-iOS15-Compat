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

## 7. Next trace targets

1. Resolve the internal helper reached by `SentrySDKInternal +load` at `0x9c20b20` and the indirect function pointer used by `ODCConversionService +load`.
2. Resolve the helper and descriptor/data arguments shared by the first three static initializer functions.
3. Identify the large static initializer's copied data and callback at `0x9ad0aa8`.
4. Correlate these exact paths with the previously observed Observation/AppIntents startup plugin factories and determine whether those factories are instantiated unconditionally or behind availability/capability gates.
5. Keep the IPA private. Commit only analysis scripts and sanitized findings.
