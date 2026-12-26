# Release IPA Startup Trace — Run #2

**Input:** pinned Release v1.0.0 IPA; SHA-256 verified by the workflow.  
**Workflow:** [Trace startup paths, expanded pass #2](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/51923746049)  
**Result:** success. The follow-up disassembly ran in an ephemeral runner and removed the downloaded IPA afterward.

## 1. Sentry launch-profile path

The call edge from `SentrySDKInternal +load` to `startLaunchProfile` and then `0x98a6ef0` is confirmed. The helper at `0x98a67dc` contains:
- three direct calls to internal runtime/support stubs;
- a conditional check of `x19`;
- an indirect call through `x19` when nonzero;
- two calls to `0x97b4700`.

This makes `x19` the next useful data-flow target. The trace still does not establish whether the launch profiling work is always active or guarded by runtime configuration.

The helper at `0x7c674f4` is a tail branch to `0x176d40`; that target is included in the next pass.

## 2. ODCConversionService +load

The indirect call in `0x9aeb640` is still present:
- date-related Objective-C message dispatch and retain;
- load a receiver-associated function pointer from offset `0x470`;
- `blr x8`.

The receiver comes from a global/object slot loaded earlier in the function. We have not yet proven the exact class or callback implementation. This remains an unresolved early-load indirect call, not a confirmed OS-version blocker.

## 3. OpenAIXPlat non-lazy +load dispatch

The 18 Objective-C IMPs are now traced to their shared dispatch targets:

- 15 Valdi module-factory `+load` methods tail-branch to `0x8abb34`.
- The two type-converter registration `+load` methods tail-branch to `0xda144`.
- `ValdiLottieAnimatedImageView +load` has a distinct path through `0xa9f7f8` and `0x264464`.

This is stronger evidence that most OpenAIXPlat non-lazy `+load` methods are thin registration trampolines rather than independent feature implementations. The shared dispatch bodies and descriptor arguments still need to be resolved.

## 4. Shared initializer helper pattern

Multiple OpenAIXPlat `__init_offsets` functions call `0xd93b4`, which:
- loads a function pointer from a structure/vtable-like object;
- invokes it indirectly;
- then loads a field at offset `0x428`.

The same initializer stubs commonly continue through `0xa9ee2c`, `0xa9ef04`, and `0xa9e694`. Other initializers call shared helper groups around `0xd8e8c`, `0xd8d54`, and `0xa9eb98`.

These are repeated patterns consistent with generated runtime/module registration, but their exact semantic roles cannot be named from branch structure alone. The third pass includes the shared +load dispatchers, the vtable callback and its nearby helpers, and the Lottie path.

## 5. Compatibility interpretation

No direct call from the inspected +load/initializer snippets to AppIntents, ActivityKit, Observation, FinanceKit, or MarketplaceKit has been demonstrated. The core framework still has strong dyld links to those frameworks. The distinction matters:

- a strong load command can independently prevent dyld from loading the image if the install name cannot be resolved;
- an API call inside an optional feature may instead be safely gated;
- a registration trampoline can install callbacks that execute much later.

We must resolve install names and startup plugin construction separately from these registration stubs before selecting a shim strategy.
