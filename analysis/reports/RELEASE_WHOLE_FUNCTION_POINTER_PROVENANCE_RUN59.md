# Release v1 whole-function pointer provenance audit — Run 59

- Workflow run: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52215324171
- Artifact: `release-v1-symbol-xref-caller-audit` (ID `18019155224`)
- Artifact SHA-256: `0abb862069ef74503a0fb209bf9c2851b3ee32be7096f413ca394983b9cfd21b`
- Pinned IPA SHA-256: `cee7a761ba17d570b27a7551db10a3e1e37803cd7c06a84c573bdd47d871b286`
- Result: full IPA audit and static tests succeeded.

## Framework / FinanceKit path

The four selected second-hop framework functions were scanned across their complete function bodies. Two functions contain three indirect calls each; all six are classified as object-field loads, not literal-pool system symbols.

### Function 0x78eda2c

| Indirect call | Target register source | Whole-function store |
|---|---|---|
| 0x78edb44 | `ldr x9, [x24, #0x8]` | none found |
| 0x78edbcc | `ldp x8, x20, [x22, #0x60]` | `stur/stp`? exact instruction: `stp x8, x20, [x22, #0x198]` at 0x78edbc8 |
| 0x78edbdc | `ldp x8, x20, [x22, #0x70]` | `stp x8, x20, [x22, #0x1a8]` at 0x78edbd8 |

Only x8, the actual BLR target register, is counted as stored; x20 is excluded.

### Function 0x78edf5c

| Indirect call | Target register source | Whole-function store |
|---|---|---|
| 0x78edf98 | `ldp x8, x20, [x22, #0x148]` | none found |
| 0x78edfac | `ldp x8, x20, [x22, #0x198]` | none found |
| 0x78edfb8 | `ldp x8, x20, [x22, #0x1a8]` | none found |

### New cross-function observation

The first function writes an indirect-call pointer to object offsets `x22+0x198` and `x22+0x1a8`; the second function later reads pointer candidates from the same numeric offsets `x22+0x198` and `x22+0x1a8`.

This is a concrete field-offset correspondence worth investigating next. It is **not yet proof** that both functions receive the same object instance, that the stored values are the same values later read, or that the targets are FinanceKit APIs. The base register `x22` is function-local and must be traced to its incoming object/argument before making that claim.

The other object-field indirect call in 0x78eda2c loads x9 from `x24+0x8`; no matching store was found in that function.

## Main executable / AppIntents path

Function `0x100056c60` still contains 90 BLR sites:
- 39 compiler stack-check calls, correctly classified as `___chkstk_darwin`.
- 6 object-field-load call sites.
- 45 unresolved indirect-target call sites.

The six object-field sites reduce to three unique load instructions:
- `0x100057264: ldr x24, [x24, #0x8]`, used by calls at 0x100057270, 0x1000572e0, and 0x10005736c.
- `0x1000575e0: ldr x8, [x8, #0x68]`, followed by a store of x8 to `[x9, #-0x100]`.
- `0x100057688: ldr x8, [x8, #0x8]`, followed by a store of x8 to `[x9, #-0x100]`.

The 45 remaining unresolved sites are not attributed to AppIntents merely because they are in a function containing an AppIntents bind xref. Nearest-xref proximity remains correlation only.

## Audit integrity and limits

- The scanner retains instructions only for selected functions, then searches the complete preceding function body for pointer loads and stores.
- Register redefinition checks prevent tracing through a later overwrite.
- Only the actual indirect-branch register is followed; paired LDP destination registers are not treated as function pointers.
- A missing store in the scanned function does not mean the pointer is uninitialized: it may be supplied by a caller, closure context, witness table, or another function.
- Static disassembly does not establish runtime reachability or API invocation.

## Next investigation

Trace the provenance of x22 and x24 in both framework functions (function prologues, incoming arguments, copies, and caller setup), then correlate the candidate shared object with allocation/initialization and the matching field offsets. Keep FinanceKit API shimming blocked until the actual indirect destinations or Swift metadata/witness-table relationships are resolved.

No compatibility shim or patched IPA is produced by this audit.
