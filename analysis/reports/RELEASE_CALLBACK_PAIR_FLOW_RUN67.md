# Callback Pair Flow Audit — Run 67

Date: 2026-12-28

## Input and reproducibility

- Repository: `q621312/ChatGPT-iOS15-Compat`
- Release IPA: `ChatGPT_1.2026.342.ipa`
- Pinned SHA-256: `cee7a761ba17d570b27a7551db10a3e1e37803cd7c06a84c573bdd47d871b286`
- Workflow run: [52218058720](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52218058720)
- Artifact ID: `18020295762`
- Artifact digest: `sha256:41565cea540dfdfaf943d51dae92cb6274ab1280a1174e313cf6c6ceb1391a46`
- Workflow head commit: `d2692e7648d06967f27902ec96d16e1960efff3f`
- Job conclusion: success; static tests, pinned IPA download/hash verification, disassembly/audits, JSON validation, and artifact upload all completed.

## Actual callback-pair result

The artifact's `framework-callback-pair-flow.json` reports:

- Selected functions: 4
- Pair observations: 17
- Cross-function pair correlations: 2

| Base + offset | Producer | Store | Consumer | Load |
|---|---|---:|---|---:|
| x22 + 0x198 | 0x78eda2c | 0x78edbc8 | 0x78edf5c | 0x78edfa8 |
| x22 + 0x1a8 | 0x78eda2c | 0x78edbd8 | 0x78edf5c | 0x78edfb4 |

Both producer stores and consumer loads use the x8/x20 register pair. Each store/load is followed by an indirect call through x8:

- 0x78edbc8 store -> 0x78edbcc BLR x8
- 0x78edfa8 load -> 0x78edfac BLR x8
- 0x78edbd8 store -> 0x78edbdc BLR x8
- 0x78edfb4 load -> 0x78edfb8 BLR x8

This is strong static evidence of a matching callback/context pair layout between the two selected functions. It does not establish that both functions operate on the same runtime object instance, nor does it resolve the callback destinations or prove that the callback is a FinanceKit entry point.

## Next analysis added after Run 67

Added `scripts/audit_function_pointer_refs.py` and tests to search the Mach-O image for aligned raw 64-bit and 32-bit occurrences of selected function addresses. The audit is integrated into the IPA workflow and will emit `framework-function-pointer-refs.json`.

This raw-byte scan is deliberately a candidate finder only. It does not decode chained fixups, pointer authentication, relative pointers, or instruction-encoded references. Its full IPA execution has not yet been confirmed; do not treat its output as evidence until a new successful workflow artifact is inspected.

## Compatibility status

No compatibility shim or patched IPA was produced by this audit. No iOS 15/16 installation, launch, or feature test was performed. Therefore this report does not increase actual compatibility completion: iOS 15 = 0%; iOS 16 = 0%.
