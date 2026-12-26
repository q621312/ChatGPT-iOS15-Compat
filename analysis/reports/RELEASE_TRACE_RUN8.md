# Release IPA Startup Trace — Run #8

**Trace commit:** [Trace register data flow around Valdi callback tables](https://github.com/q621312/ChatGPT-iOS15-Compat/commit/6fb9daf816918f0e2c9f580028d8d703148b73fb)  
**Workflow:** [Run #8](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/51924655409)  
**Result:** succeeded. The pinned Release IPA was downloaded to the ephemeral runner, SHA-256 verified, analyzed, and removed. No binary artifact was uploaded. Static repository validation also passed in [Run #70](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/51924655326).

## 1. Multiple indexed callback tables

The expanded disassembly confirms at least two separate indexed indirect-call paths in the Valdi registration machinery:

- `0xd9864`: `ldr x8, [x23, x8, lsl #3]` followed by `blr x8`. The base is adjusted in the function with `add x23, x23, #0xe20`.
- `0xd963c`: loads a 32-bit index from `[x22, #0x18]`, adjusts a table base with `add x27, x27, #0xe38`, then loads a function pointer using `ldr x8, [x27, w28, uxtw #3]` and calls it.
- `0xd9774` and `0xd99cc`: additional indexed table dispatches use `x23` with an `0xe20` adjustment and guarded `blr x8` calls.
- `0xd8df0` and `0xd8b44`: load callback pointers from object fields and invoke them indirectly.

These are runtime object/table lookups, not evidence of a statically linked symbol address. The bounded disassembly identifies the access pattern and offsets, but not the object layout's semantic field names, table contents, or the code that populates each table.

## 2. What the new trace did not establish

No direct call to AppIntents, ActivityKit, Observation, FinanceKit, or MarketplaceKit was identified in these bounded callback functions. That does not prove the frameworks are unused or safe to remove. The trace is not a complete whole-program call graph, and indirect callbacks remain unresolved.

The Lottie path and converter helper chains remain as described in earlier reports; no unsupported Apple API was identified in those bounded snippets.

## 3. Compatibility-sensitive linked frameworks

The workflow again reports:
- Core: ActivityKit, AppIntents, FinanceKit, MarketplaceKit, Observation.
- OpenAIXPlat: Observation.

These are linked-framework presence findings. A separate import/binding and process-load analysis is still required to distinguish actual launch blockers from optional or lazily reached code.

## 4. Next investigation

The next pass should widen the data-flow window around the Valdi dispatch functions and identify where the object bases and callback arrays are initialized or populated. In parallel, inspect the app's exact strong-load dependency graph and symbol bindings, with special attention to Observation and FinanceKit/MarketplaceKit. ODC's unresolved indirect callback remains a separate thread.

## 5. Limits

This report describes bounded static disassembly of the pinned Release IPA. It does not identify the callback implementations, prove an unavailable API invocation, establish iOS 15/16 launchability, or claim a working compatibility port. No modified IPA or Apple-platform build was produced.
