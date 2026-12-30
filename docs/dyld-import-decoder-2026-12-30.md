# Read-only dyld import decoding stage (2026-12-30)

## Scope

`scripts/dyld_bind_decoder.py` adds independently written, read-only decoders for two dyld metadata families:

- Classic bind opcode streams: normal, weak and lazy bind stream semantics; symbol names, dylib ordinals, weak-import flag, bind type, addend, segment index/offset, VM address and file-backed offset are retained.
- Chained-fixups import tables: import formats 1, 2 and 3; signed library ordinal, weak-import bit, symbol-pool offset and addend are decoded.

The thin-arm64 Mach-O walker reads load commands, preserves dylib load-command order for two-level namespace ordinal resolution, and decodes normal, weak and lazy classic bind streams plus chained import tables. It now also walks chained pointer chains for `DYLD_CHAINED_PTR_64` (2), `DYLD_CHAINED_PTR_64_OFFSET` (6), `DYLD_CHAINED_PTR_ARM64E` (1), `DYLD_CHAINED_PTR_ARM64E_USERLAND` (9), and `DYLD_CHAINED_PTR_ARM64E_USERLAND24` (12), mapping bind and rebase records to concrete VM addresses and file offsets. ARM64e handling distinguishes authenticated from unauthenticated binds, applies the appropriate 16- or 24-bit import ordinal, uses the ARM64e chain stride, and sign-extends the unauthenticated 19-bit pointer addend. Multi-start page entries are handled using their indices in the combined page-start/overflow array. Other pointer formats remain explicitly rejected until separately implemented. The decoder deliberately rejects threaded classic binds, unknown opcodes, unsupported chained import/pointer formats, malformed offsets and truncated data.

## What is not implemented

This is not a Mach-O rewriter and does not mutate any bytes. The chained import table is not itself a list of pointer locations; the walker now follows page starts and multi-start overflow entries to map each bind import ordinal to concrete slots. It remains a read-only inventory tool.

The current walker enumerates classic bind slots and maps chained bind imports to concrete slots for pointer formats 1, 2, 6, 9 and 12. It also emits chained rebase slots with format-aware target classification: preferred VM address versus image-relative VM offset. Authenticated ARM64e binds and rebases preserve diversity, address-diversity and key metadata; this is metadata extraction only, not PAC signing or pointer rewriting. Rebase target interpretation is limited to the supported formats and has not been validated against a production target IPA. A complete production IPA run has not been performed. The IPA itself is not present in this repository or the CI runner, and no claim is made that this decoder has parsed the user's private ChatGPT binary.

## Safety properties

- Read-only functions only; no binary write path exists.
- Provider identity is derived from the ordered dylib load-command list plus the encoded library ordinal.
- Weak import state and addends are preserved in output.
- Unsupported threaded binds and formats fail closed.
- Synthetic tests do not require or redistribute proprietary binaries.

## Validation

GitHub Actions run #36 passed all compatibility policy, inventory, FinanceKit contract, Swift demangling, dry-run planner and dyld decoder test steps. The dyld suite includes synthetic chained pointer fixtures, concrete file/VM slot mapping, multi-start overflow traversal, authenticated ARM64e bind metadata, ARM64e authenticated and unauthenticated rebase decoding, 64-bit offset rebase classification, non-authenticated ARM64e addend sign extension, USERLAND24 ordinals, and fail-closed handling of other formats. A passing CI run validates synthetic decoder contracts only; it does not establish target-device compatibility or authorize a rewrite.
