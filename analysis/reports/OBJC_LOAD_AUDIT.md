# Objective-C Non-Lazy Class and +load Audit

**Baseline:** user-supplied ChatGPT iOS 1.2026.342 decrypted IPA, inspected locally.  
**Images inspected:** main `ChatGPT` executable and `OpenAIXPlat.framework/OpenAIXPlat`.  
**Method:** decode arm64 `DYLD_CHAINED_PTR_64_OFFSET` metadata pointers, follow `__objc_nlclslist` to class/metaclass `class_ro_t` records, decode relative method-list selector references, and resolve `+load` IMP addresses. Then inspect OpenAIXPlat instructions around the resolved IMPs with `llvm-objdump`.  
**Boundary:** static analysis only. No app execution, iOS 15/16 device test, or dyld failure reproduction.

## 1. Resolved non-lazy classes

The earlier metadata-only audit found 23 non-lazy class slots across the two images. This pass resolved every slot to a class name and found a class method named `load` in each corresponding metaclass method list.

### Main executable: 5 classes

| Class | Class-method list observations |
|---|---|
| `SentryCrashDefaultMachineContextWrapper` | `+load` |
| `SentryAppStartTrackerHelper` | `+load` |
| `SentrySDKInternal` | `+load`, plus 76 other class methods |
| `SentrySysctlObjC` | `+load` |
| `ODCConversionService` | `+load`, `+sharedInstance` |

The `SentrySDKInternal` class-method list includes selectors such as `initialize`, `startWithOptions:`, `installIntegrations`, `startSession`, `endSession`, and `startProfiler`. This identifies potential startup work to trace; selector presence alone does not establish when each method is called.

### OpenAIXPlat: 18 classes

| Class | Initial `+load` implementation category |
|---|---|
| `SCValdiDrawingModuleFactory` | Tail-branches to `_SCValdiModuleFactoryRegisterWithClass` |
| `OAIAddressAutocompleteNativeAddressAutocompleteModuleFactoryImpl` | Same module-factory registration path |
| `ValdiLottieAnimatedImageView` | Calls `_objc_opt_class`, then `_SCValdiRegisterViewClassReplacement` |
| `ValdiLottieNativeLottieModuleFactoryImpl` | Module-factory registration path |
| `ValdiFilePreviewFactoryModuleFactoryImpl` | Module-factory registration path |
| `ValdiGlassPillPickerFactoryModuleFactoryImpl` | Module-factory registration path |
| `ValdiNativeListFactoryModuleFactoryImpl` | Module-factory registration path |
| `ValdiAudioPlayerNativeAudioPlayerModuleFactoryImpl` | Module-factory registration path |
| `OAIChatGPTApplicationNativeChatGPTApplicationModuleFactoryImpl` | Module-factory registration path |
| `SCCValdiOctaneTypesConverterRegistration` | Passes a static registration descriptor to a shared helper |
| `ValdiMobileFileSaverNativeMobileFileSaverModuleFactoryImpl` | Module-factory registration path |
| `SCValdiPlatformAlertNativePlatformAlertModuleFactoryImpl` | Module-factory registration path |
| `SCValdiPlatformBrowserNativePlatformBrowserModuleFactoryImpl` | Module-factory registration path |
| `OAIValdiFilePickerNativeFilePickerModuleFactoryImpl` | Module-factory registration path |
| `OAIValdiLocationServiceNativeLocationServiceModuleFactoryImpl` | Module-factory registration path |
| `OAIValdiIOSNativeVoiceServiceModuleFactory` | Module-factory registration path |
| `SCValdiWebViewNativeModuleFactory` | Module-factory registration path |
| `SCCBridgeObservablesTypesConverterRegistration` | Passes a static registration descriptor to a shared helper |

All 18 resolved IMP addresses fall inside the OpenAIXPlat `__TEXT,__text` range.

## 2. Instruction-level findings in OpenAIXPlat

The 15 module-factory classes listed above have very small `+load` implementations that tail-branch directly to `_SCValdiModuleFactoryRegisterWithClass`. In the inspected implementation, that helper constructs a stack block and calls `_SCValdiModuleFactoryRegisterWithBlock`. This is evidence of eager Valdi module-factory registration during Objective-C class loading.

`ValdiLottieAnimatedImageView +load` obtains the view class using `_objc_opt_class` and tail-branches to `_SCValdiRegisterViewClassReplacement`.

The two converter-registration classes load static descriptor addresses and branch to a shared helper at `0xda144`. The callback code associated with the Octane registration references the strings `SCValdiBridgeSignal`, `SCValdiBridgeWritableSignal`, `makeSignalConverter@valdi_octane/src/NativeSignalConverter`, and `makeWritableSignalConverter@valdi_octane/src/NativeSignalConverter`.

The inspected OpenAIXPlat `+load` stubs and the resolved module-factory helper show Objective-C/Valdi registration work. This narrow trace did not reveal direct calls from those stubs to AppIntents, ActivityKit, Observation, FinanceKit, or MarketplaceKit. That is **not** proof those APIs are absent from later factory callbacks or other startup paths.

## 3. Compatibility interpretation

1. These 23 `+load` methods are genuine early Objective-C runtime work, not merely unused class metadata.
2. OpenAIXPlat eagerly registers several ChatGPT native module factories before ordinary app lifecycle callbacks. This means module availability and class registration need to be considered separately from when a module is first invoked.
3. The main executable's Sentry and ODC classes are also non-lazy and have `+load`; their implementations have not yet been disassembled in this pass.
4. The presence of `+load` does not itself prove an iOS 15/16 launch blocker. A blocker requires evidence of a missing strong symbol, an unguarded unavailable API call, an incompatible runtime assumption, or a reproduced launch failure.
5. Do not delete `__objc_nlclslist` entries, strip `+load`, or suppress factory registration as a compatibility workaround. Doing so could silently remove required native modules.

## 4. Reproduction

Run the new read-only auditor against an extracted Mach-O image:

```sh
python3 scripts/audit_objc_load_methods.py /path/to/ChatGPT
python3 scripts/audit_objc_load_methods.py /path/to/OpenAIXPlat
```

The script requires `llvm-objdump` and currently targets the chained-pointer encoding observed in these arm64 images (`DYLD_CHAINED_PTR_64_OFFSET`, format 6). It prints class names, resolved `+load` implementation addresses, and whether each address falls within `__text`.

## 5. Next trace targets

1. Disassemble the five main-executable `+load` implementations, especially `SentrySDKInternal` and `ODCConversionService`.
2. Follow the seven core-framework `__init_offsets` targets and correlate them with Observation/AppIntents plugin registration.
3. Determine whether the FinanceKit periodic-sync plugin is instantiated unconditionally or behind a capability/availability gate.
4. Trace Valdi factory registration to the point where individual modules are instantiated, then map any iOS 17/18-only API usage to availability checks.
5. Keep the IPA private. Commit only the original analysis script and this sanitized report.
