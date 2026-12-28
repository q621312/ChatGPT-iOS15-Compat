# Initializer indirect-call classification — Run 52257211880

Date: 2026-12-28  
Input: ChatGPT 1.2026.342 Release v1.0.0; pinned IPA SHA-256 `cee7a761ba17d570b27a7551db10a3e1e37803cd7c06a84c573bdd47d871b286`

## First-hop local-callee expansion

The 33 initializer functions were disassembled, then direct-call targets in local `__TEXT,__text` were expanded by one call-graph hop.

| Image | Local direct targets | Functions resolved | Instructions | BL | BLR |
|---|---:|---:|---:|---:|---:|
| ChatGPT.framework | 1 | 1 | 39 | 5 | 0 |
| OpenAIXPlat.framework | 15 | 15 | 474 | 55 | 10 |
| **Total** | **16** | **16** | **513** | **60** | **10** |

The platform local-callee imports resolve primarily to C++ runtime and system support symbols: `__Unwind_Resume`, `___cxa_atexit`, `___cxa_guard_acquire/release/abort`, `__Znwm`, shared-weak-count release, stack-check, and Boost.Asio internals. The core local callee calls Orbit renderer helpers, `_memmove`, and unwind support.

## Indirect-call evidence

### ChatGPT.framework

The only initializer-level indirect call is at `0x9ad0ac0` in function `0x9ad0aa8`. The preceding instructions load a function pointer from global slot `0xd3ba6d8`. Its chained fixup resolves to:

- Library: `/usr/lib/libSystem.B.dylib`
- Symbol: `___chkstk_darwin`
- Pointer format: `DYLD_CHAINED_PTR_64_OFFSET`
- Import ordinal: 6333

The function sets up a large stack allocation immediately after this call. This identifies the indirect call as the Darwin stack-probing routine, not an unavailable iOS framework API.

### OpenAIXPlat.framework

The 26 initializer-level BLR instructions fall into several recognizable C++ dispatch patterns:

- Functions `0x56908`, `0x57450`, `0x74460`, and `0x68480` decrement an atomic reference count, load a vtable entry at object offset `+0x10`, and invoke it when the count reaches zero. This is consistent with shared-pointer/object destruction.
- Functions including `0x49af0`, `0x4a788`, `0x4b8d0`, `0x51b54`, `0x523a0`, `0x83bd0`, `0x84860`, `0x85fcc`, and `0xca03c` call local helper `0xd93b4`; that helper loads an object's vtable slot at `+0x10` and dispatches through it. These paths are consistent with C++ virtual callback/registration machinery.
- Function `0x8e75d4` calls a vtable entry at offset `+0x30`; its concrete class/method identity remains unresolved.
- Local helper `0x6c084` also contains indirect callback dispatch; its final register value comes through a stack-passed object, so a nearby earlier ADRP is not sufficient to claim a global function-pointer slot.

These are static code-shape classifications, not runtime execution proofs.

## Compatibility significance

The initializer-level indirect call in the core framework is now resolved to a standard libSystem stack-probe routine. The platform indirect-call patterns examined so far are consistent with C++ virtual methods, callback wrappers, and reference-counted object cleanup. Together with the direct-stub import inventory, this provides stronger evidence that the currently examined initializer paths are not directly invoking the five missing system frameworks.

This does not clear the strong `LC_LOAD_DYLIB` dependencies. It also does not prove every indirect call safe: the platform vtable targets and deeper local call graph still need tracing, and app launch/device testing has not occurred.

## Evidence

- [First-hop local-callee and full instruction trace workflow](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52257211880)
- [Global chained-fixup lookup workflow](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52257523317)
- Artifact for the full instruction trace: `18034131906`
- Artifact for the chained-fixup lookup: `18033648067`

## Next work

1. Keep the global-slot resolver conservative: require the last definition of the BLR register to be the ADRP+LDR chain; reject stale register definitions.
2. Trace vtable objects and callback targets for the remaining platform BLR instructions.
3. Correlate local helper functions with the existing missing-framework import/xref audit.
4. Only after loader and call-site strategy is defensible, create an experimental weak-link patch on a copy of the IPA.
