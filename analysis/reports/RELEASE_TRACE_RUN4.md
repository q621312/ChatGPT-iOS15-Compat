# Release IPA Startup Trace — Run #4

**Workflow:** [Trace startup paths, shared dispatcher pass #4](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/51923910650)  
**Result:** success. The workflow downloaded and SHA-256 verified the pinned Release asset, completed the expanded trace, and removed the temporary IPA. No binary artifact was uploaded.

## 1. Valdi module-factory dispatcher

The shared dispatcher at `0x8abb34` loads an object from receiver offset `0x770`, calls helper routines, enters `0xd8e8c` and `0xd8df0`, and performs guarded indirect calls through function pointers stored in stack-referenced objects. This confirms that the module-factory path is not just a passive list of class names: it proceeds through a registration/initialization sequence with callbacks. The callback identities and exact field semantics remain unresolved.

## 2. Converter registration

The two converter hooks converge on `0xda144`. Its conditional branches lead to `0xda174`, `0xda194`, and `0xda1b8`; the bounded disassembly did not expose further branch/load instructions at those destinations. The descriptor's semantics and registration callback therefore remain unknown.

## 3. Lottie replacement path

The Lottie hook's path enters `0x264464` and then `0x2644c4`. That helper checks an object field at offset `0xf0`; when absent, it obtains a value from another object at offset `0xc00`, then calls shared helpers including `0xaa3ea0`, `0xa9f750`, and `0xa9f8e8`. This is consistent with conditional setup/replacement state, but does not identify an iOS-version-sensitive API.

## 4. Remaining unresolved paths

- Sentry's launch-profile helper still reaches a bounded leaf at `0x176d40`; no direct unavailable-API reference was exposed.
- ODC's `+load` still calls a function pointer read from receiver offset `0x470`; the pointer's initialization source is not yet identified.
- No direct evidence in this pass ties the Valdi or Lottie registration paths to the strong imports of AppIntents, ActivityKit, FinanceKit, MarketplaceKit, or Observation.

## 5. Interpretation and limits

Run #4 narrows the OpenAIXPlat startup work to callback/data-flow resolution rather than additional independent `+load` implementations. It does not establish that these callbacks are safe on iOS 15/16, and it does not resolve the separate dyld risk from strong compatibility-sensitive framework dependencies in the core ChatGPT framework.

The IPA and extracted Mach-O files remained on the ephemeral runner and were removed. Only sanitized control-flow summaries were emitted.
