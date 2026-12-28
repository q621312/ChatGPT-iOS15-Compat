# Release v1 IPA Function-Window Pointer Store Audit — Run 58

Date: 2026-12-28
Repository: q621312/ChatGPT-iOS15-Compat
Pinned IPA SHA-256: `cee7a761ba17d570b27a7551db10a3e1e37803cd7c06a84c573bdd47d871b286`

## Execution

- Full IPA audit: [GitHub Actions Run 52213658346](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52213658346) — success.
- Static tests passed; LLVM installed; pinned IPA downloaded and hash-verified; both Mach-O images audited; JSON artifact uploaded.
- Artifact ID: `18017992188`
- Artifact digest: `sha256:d50acf526b352c1f53b1c30042102153ae08ee014cbbf74b4c56bcd6675554c2`

## Framework-side indirect sites

Across four selected framework functions, six indirect branch sites were found, all classified as `object_field_load`.

Two sequences in `0x78eda2c` include an explicit same-function pointer copy before the call:

| Load | Store | Call |
|---|---|---|
| `ldp x8, x20, [x22, #0x60]` at `0x78edbc4` | `stp x8, x20, [x22, #0x198]` at `0x78edbc8` | `blr x8` at `0x78edbcc` |
| `ldp x8, x20, [x22, #0x70]` at `0x78edbd4` | `stp x8, x20, [x22, #0x1a8]` at `0x78edbd8` | `blr x8` at `0x78edbdc` |

The first site in this function loads `x9` from `[x24, #0x8]` before `blr x9`; no matching store appears in the retained preceding window.

In `0x78edf5c`, three sites load `x8` from `x22+0x148`, `x22+0x198`, and `x22+0x1a8`. The immediate retained windows do not show a corresponding store before those calls. This may mean initialization occurs earlier in the same function, in another function, or through an object constructor; the short-window audit cannot decide which.

## Main executable AppIntents-associated function

The selected function `0x100056c60` has 90 indirect calls:
- 39 `compiler_stack_check`
- 3 `object_field_load`
- 48 `unresolved_indirect_target`

The three object-field loads are at `0x100057270` (x24+0x8), `0x100057600` (x8+0x68), and `0x1000576a0` (x8+0x8). Function-level correlation with an AppIntents bind xref does not prove that these indirect calls invoke AppIntents.

## Limits and next step

The store search in this run is limited to the retained eight-instruction context. The next audit expands pointer-load/store correlation to the full selected function, while keeping the short context separately for review. That should identify earlier same-function stores without implying interprocedural provenance or resolving the final indirect target.

This is static evidence only. No compatibility shim, patched IPA, or iOS 15/16 device validation is claimed.
