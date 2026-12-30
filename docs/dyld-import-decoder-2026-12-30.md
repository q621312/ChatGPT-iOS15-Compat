# Read-only dyld import decoding stage (2026-12-30)

## Scope

`scripts/dyld_bind_decoder.py` adds independently written, read-only decoders for two dyld metadata families:

- Classic bind opcode streams: normal, weak and lazy bind stream semantics; symbol names, dylib ordinals, weak-import flag, bind type, addend, segment index/offset, VM address and file-backed offset are retained.
- Chained-fixups import tables: import formats 1, 2 and 3; signed library ordinal, weak-import bit, symbol-pool offset and addend are decoded.

The thin-arm64 Mach-O walker reads load commands, preserves dylib load-command order for two-level namespace ordinal resolution, and decodes normal, weak and lazy classic bind streams plus chained import tables. The decoder deliberately rejects threaded bind opcodes, unknown opcodes, unsupported chained import formats, malformed offsets and truncated data. It does not silently reinterpret an unsupported encoding.

## What is not implemented

This is not a Mach-O rewriter and does not mutate any bytes. In particular, the chained import table is not itself a list of pointer locations: a subsequent chained-pointer walk is still required to map each import ordinal to every concrete slot. The existing `trace_release_startup.py` contains an address-targeted chained-fixup walk; it has not yet been generalized into a full-image slot enumerator here.

The current walker enumerates classic bind slots and chained import-table records. It does not yet traverse every chained pointer chain to map each chained import ordinal to all concrete slot addresses. Its pure decoding functions and synthetic whole-file Mach-O fixture are unit-tested. The IPA itself is not present in this repository or the CI runner, and no claim is made that the new decoder has parsed the user's private ChatGPT binary.

## Safety properties

- Read-only functions only; no binary write path exists.
- Provider identity is derived from the ordered dylib load-command list plus the encoded library ordinal.
- Weak import state and addends are preserved in output.
- Unsupported threaded binds and formats fail closed.
- Synthetic tests do not require or redistribute proprietary binaries.

## Validation

GitHub Actions run #24 passed `tests/test_dyld_bind_decoder.py` alongside the existing compatibility policy, inventory and dry-run planner suites. The new synthetic whole-file fixture verifies load-command parsing, dylib ordinal resolution and classic bind slot location. A passing CI run validates synthetic decoder contracts only; it does not establish target-device compatibility or authorize a rewrite.
