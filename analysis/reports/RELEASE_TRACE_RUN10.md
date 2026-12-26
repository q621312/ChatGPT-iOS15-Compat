# Release IPA Startup Trace — Run #10

**Trace commit:** [Trace Valdi registration helper feeding callback dispatch](https://github.com/q621312/ChatGPT-iOS15-Compat/commit/3bbdabf506e324476bf7716734f1b48cffa783ac)  
**Workflow:** [Run #10](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/51924899969)  
**Static validation:** [Run #74](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/51924899988)  
**Result:** both workflows succeeded. The pinned Release IPA was downloaded to an ephemeral runner, SHA-256 verified, analyzed, and removed. No binary artifact was uploaded.

## 1. New upstream object-construction evidence

The expanded trace follows `0xd8f1c` into `0x10bd4c` and captures the caller's setup sequence:

- `0xd8f1c` requests an `0x88)-byte allocation through `0xa9edfc`.
- It initializes several pointer-sized fields to zero and writes adjusted addresses derived from registers (`x8 + 0xe60`, `x9 + 0xdf0`) into the new object.
- It passes the object region at `x0 + 0x38` to `0x10bd4c`.
- It then stores the resulting object pointers into the caller-owned structure and enters `0xd8b44`.

This is stronger evidence of an object setup/registration path feeding the previously observed callback machinery. However, the bounded trace of `0x10bd4c` itself only shows its entry address as a call target; it does not yet expose its body. Therefore its exact semantics and whether it populates a callback table remain unproven.

## 2. Related container and callback paths

- `0xd8df0` loads a callback pointer from an object supplied through `x20` (the pointer is obtained from the object at offset `0x10`, then a function pointer at offset `0x10` within that structure) and invokes it with `blr x8`. It also updates a compact record in a growable container.
- `0x10d4a8` and `0x10d314` are called by `0x10c11c`; their captured paths include bounds/size checks, allocation/helper calls, and cleanup. They appear to support dynamic container/object management, but their data structures are not semantically identified.
- `0xd963c` continues to show a table dispatch indexed by a 32-bit field at offset `0x18`, using a table base adjusted by `0xe38`.
- `0xd9864`, `0xd9774`, and `0xd99cc` retain the separate indexed dispatch family using a base adjusted by `0xe20`.

The combined evidence supports runtime object-backed callback dispatch and a nearby object-construction path. It does not yet connect the constructor's fields to the exact callback table entries.

## 3. Compatibility findings unchanged

No direct call to AppIntents, ActivityKit, Observation, FinanceKit, or MarketplaceKit was identified in the bounded callback/helper snippets captured in this run. The selected linked-framework inventory remains:

- Core: ActivityKit, AppIntents, FinanceKit, MarketplaceKit, Observation.
- OpenAIXPlat: Observation.

These remain framework-linkage observations, not proof that every framework is exercised at launch or that any one of them is the confirmed crash cause on iOS 15/16.

## 4. Next investigation

1. Disassemble the actual body around `0x10bd4c` and its adjacent helper targets, extending the trace only where call-flow evidence supports it.
2. Trace the origin and lifetime of the adjusted addresses written by `0xd8f1c`; determine whether they point to static descriptors, vtables, or callback arrays.
3. Follow the indirect callback stored at the object field used by `0xd8df0` back to its initializer/registration site.
4. Continue the separate ODC callback-offset `0x470` initialization investigation.
5. Map strong-linked framework dependencies against actual process-load requirements before proposing any compatibility shim.

## 5. Limits

This is bounded static disassembly of the pinned Release IPA. It does not identify the invoked callback implementations, prove an unavailable API invocation, establish iOS 15/16 launchability, or claim a working compatibility port. No modified IPA or Apple-platform build was produced.
