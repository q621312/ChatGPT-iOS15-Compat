# Original ChatGPT 1.2026.342 IPA: real Mach-O fixup audit

Date: 2026-12-30

## Input identity

- Release asset: `ChatGPT_1.2026.342.ipa`
- Source: https://github.com/q621312/ChatGPT-iOS15-Compat/releases/tag/v1.0.0
- SHA-256: `cee7a761ba17d570b27a7551db10a3e1e37803cd7c06a84c573bdd47d871b286`
- The CI job downloaded the release asset and verified this digest before scanning.
- The IPA was read-only; no executable or package content was modified.

## Inventory result

| Measure | Result |
|---|---:|
| ARM64 Mach-O images/slices parsed | 19 |
| Unsupported Mach-O images | 0 |
| Mach-O parse failures | 0 |
| Main ChatGPT executable parsed | Yes |
| Classic bind slots successfully decoded | 5,238 |
| Chained bind slots | 167,299 |
| Chained rebase slots | 1,041,387 |
| Total fixup-slot entries | 1,213,924 |
| Unique physical fixup slots | 1,213,922 |
| Overlapping physical slot entries | 2 |
| Unique library/symbol pairs represented by fixup slots | 19,854 |
| Classic bind stream errors | 0 |

The scan selected ARM64 slices from FAT/FAT64 containers and walked thin ARM64 images. The two Watch app binaries that were initially classified as unsupported FAT containers were subsequently covered by ARM64 slice selection.

## Classic-bind cursor arithmetic and recovery status

The original audit reported 101 classic-bind offset overflow events in the regular bind streams of LiveKitWebRTC and Lottie. The first recovery change correctly stopped cascaded diagnostics after an invalid cursor, reducing the count to 11, but the remaining records all had the same opcode pattern: `BIND_OPCODE_ADD_ADDR_ULEB` (`0x80`) with a valid 10-byte ULEB operand whose unsigned value was near `2^64`.

The raw operand and cursor values showed that these were intentional modulo-`2^64` cursor movements, not invalid positive offsets. For example, LiveKitWebRTC's first record had a prior segment offset of 101,392 and an unsigned delta of `2^64 - 101,344`, producing offset 48 under 64-bit unsigned arithmetic.

This interpretation was checked against dyld's implementation: the classic bind cursor is a `uintptr_t`; `BIND_OPCODE_ADD_ADDR_ULEB` performs `address += read_uleb128(...)`; and segment-end validation occurs when a bind is emitted, not during cursor-only movement. See [dyld source: ADD_ADDR_ULEB and bind-time bounds check](https://github.com/aosm/dyld/blob/master/src/ImageLoaderMachOCompressed.cpp#L3801-L3841). The decoder now mirrors that behavior: cursor arithmetic wraps modulo 64 bits, and an out-of-segment cursor is rejected only if a bind is attempted there. A cursor may move outside and then return inside the segment before the next bind.

The read-only rerun of the exact v1.0.0 IPA then produced:

- LiveKitWebRTC regular bind stream: 1,021 slots recovered, 0 skipped; lazy bind: 381 slots.
- Lottie regular bind stream: 3,244 slots recovered, 0 skipped; lazy bind: 581 slots; weak bind: 2 slots.
- All 11 previous offset errors eliminated; all 2,734 previously skipped regular-bind operations recovered.
- All 19 ARM64 images parsed, with zero unsupported images and zero parser-level errors.

The total classic-bind inventory rose from 2,504 to 5,238. This increase is the 2,734 recovered slots, not fabricated records. Chained bind/rebase counts remain unchanged. The two overlapping physical slot addresses in Lottie remain separately represented by their regular and weak-bind stream records; unique physical-slot accounting still excludes the two duplicate entries.

The decoder still validates each emitted bind against its selected segment and file-backed range. It does not relax malformed ULEB checks, invent slots, or treat cursor-only movement as a binding.
## Validation

- Earlier compatibility/policy workflow run #79: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52712116777
- Latest successful wraparound-semantics audit: [run #22](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52714667176), artifact `chatgpt-v1-original-ipa-macho-fixup-audit`
- Latest policy-linked slot artifact: `chatgpt-v1-policy-linked-fixup-slots` (run #79)

Run #22 verified the original IPA digest and completed the read-only audit with 0 classic-bind stream errors. The policy workflow for the final regression-test fixture correction is tracked separately; do not treat its checks as passed until its run completes.

## What this does not establish

- No compatibility dylib has been linked into ChatGPT.
- No Mach-O bind slot has been rewritten.
- No PAC signing, runtime ASLR relocation, or code signing has been performed.
- The audit does not establish that a particular unavailable API is reached during launch, or that a proposed shim has correct Swift ABI and runtime semantics.
- No modified IPA has been installed or tested on iOS 15 or iOS 16.2 hardware.

Next engineering target: regenerate the policy-linked fixup inventory against the recovered classic-bind slots, then extend ABI and caller-path review across the 543 imported symbols that still lack exact symbol-level policy.
