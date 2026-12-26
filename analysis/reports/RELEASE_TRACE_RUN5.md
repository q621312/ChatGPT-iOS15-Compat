# Release IPA Startup Trace — Run #5

**Workflow:** [Trace startup paths, shared dispatcher pass #5](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/51924192547)  
**Static validation:** [Repository checks run #63](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/51924192493)  
**Result:** both workflows succeeded. The trace workflow re-downloaded and verified the pinned Release IPA, ran the expanded disassembly, and removed the temporary IPA. The repository workflow compiled scripts/tests, ran the synthetic Mach-O parser tests, and validated repository structure/artifact policy.

## 1. Valdi module-factory callback path

The shared dispatcher at `0x8abb34` calls `0xd8e8c` and `0xd8df0`. The latter performs a guarded indirect call through `x8`, then follows a branch through `0xd99cc` and cleanup/helper paths. This supports the conclusion that module registration executes callback-driven work rather than merely storing class names. The target of the indirect call is still data-dependent and has not been resolved to a concrete symbol or API.

## 2. Converter-related paths

The deeper helper paths `0x10d4a8` and `0x10d314` contain bounds/condition checks, allocate or manage temporary objects through common helpers, and call shared routines. The surrounding dispatcher still contains indirect calls through `x8`. The current evidence does not identify the converter descriptor types or any old-OS-only API.

## 3. Lottie and helper paths

The Lottie branch remains a separate conditional setup path. The newly traced helper addresses `0xa9f900`, `0xa9f930`, `0xa9f858`, and `0xaa3ea0` did not expose direct branch/load instructions in the bounded summaries. This is insufficient to classify their semantics.

## 4. Interpretation and limits

The fifth pass advances the call graph but still does not identify a specific unsupported API invoked from these registration callbacks. It does not clear the strong dyld dependencies on AppIntents, ActivityKit, FinanceKit, MarketplaceKit, or `libswiftObservation.dylib`. Those remain the higher-priority loader-risk investigation.

No iOS device execution, app rebuild, or compatibility success is claimed. The private IPA and extracted binaries were not retained in the repository or uploaded as artifacts.
