# Initializer direct-call symbol resolution — Run 52256284139

Date: 2026-12-28  
Input: ChatGPT 1.2026.342 Release v1.0.0; pinned IPA SHA-256 `cee7a761ba17d570b27a7551db10a3e1e37803cd7c06a84c573bdd47d871b286`

## Result

All 33 initializer functions were disassembled and their direct branch targets were mapped against Mach-O sections, `LC_SYMTAB`, `LC_DYSYMTAB`, and the indirect symbol table.

| Image | Initializer functions | BL instructions | Unique direct target edges within functions | BLR instructions |
|---|---:|---:|---:|---:|
| ChatGPT.framework | 7 | 14 | 14 | 1 |
| OpenAIXPlat.framework | 26 | 89 | 81 | 26 |
| **Total** | **33** | **103** | **95** | **27** |

Correction to the earlier call-edge summary: the workflow log's `direct_calls=95` was the sum of unique per-function direct target edges, not the raw number of BL instructions. The actual instruction count is 103 BL instructions. There are 27 BLR instructions and no BR instructions in these 33 initializer functions.

## Imported direct-call targets

The 66 direct target edges landing in Mach-O stub sections were resolved through the indirect-symbol table (plus one Objective-C stub that remains unmapped). The mapped imports are ordinary runtime, libc, pthread, backtrace, unwind, allocator, and C++ runtime symbols.

### ChatGPT.framework
- `___cxa_atexit`: 4 edges
- `_objc_autoreleasePoolPush`: 3
- `_objc_retainAutoreleasedReturnValue`: 1
- `_memcpy`: 1
- `___stack_chk_fail`: 1
- C++ `basic_string::__init`: 1
- `_asin`: 1
- One Objective-C stub target at `0x9bfe1a0` is still unmapped.

The other direct calls include local `_orbit_preset_copy_appearance`.

### OpenAIXPlat.framework
Mapped stub imports include:
- `___cxa_atexit`: 14
- `__Unwind_Resume`: 12
- `___stack_chk_fail`: 10
- `_objc_autoreleasePoolPush`: 4
- `__Znwm`: 3
- `__shared_weak_count::__release_weak`: 3
- `_objc_autoreleasePoolPop`: 2
- Boost.Asio service destructor: 2
- `___cxa_guard_acquire`, `___cxa_guard_abort`, `_backtrace`, and `_pthread_key_create`: 1 each.

The 26 direct targets not resolved to an imported stub symbol land in local `__TEXT,__text` and need function-level tracing. They are not evidence of missing framework calls.

## Compatibility significance

This is useful negative evidence: none of the mapped direct imported stub targets in these static initializers names AppIntents, ActivityKit, FinanceKit, MarketplaceKit, or libswiftObservation. Therefore, the currently observed direct initializer import calls do not identify a missing-framework API invocation.

This does **not** clear the strong `LC_LOAD_DYLIB` loader blockers, nor prove the 27 indirect BLR calls are safe. The Objective-C stub at `0x9bfe1a0` and the 26 local platform call targets remain follow-up items. Runtime launch/device behavior is not established.

## Validation and evidence

- [Static repository checks](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52256284071) passed, including the synthetic Mach-O parser and indirect-stub mapping tests.
- [Full initializer symbol-resolution audit](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52256284139) passed.
- Artifact ID: `18034386527`.

## Next pass

1. Record each BLR instruction's exact address and operand register.
2. Trace the 26 platform local helper targets and the Objective-C stub target.
3. Correlate indirect callback loads/stores with the existing xref/caller reports.
4. Keep the strong dylib load-command blocker separate from optional feature-path mitigation.
