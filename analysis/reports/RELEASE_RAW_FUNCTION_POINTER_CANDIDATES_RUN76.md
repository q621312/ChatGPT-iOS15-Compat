# Raw Function-Pointer Candidate Audit — Run 76

Date: 2026-12-28

## Reproducibility

- Repository: q621312/ChatGPT-iOS15-Compat
- Pinned Release IPA: ChatGPT_1.2026.342.ipa
- Expected SHA-256: `cee7a761ba17d570b27a7551db10a3e1e37803cd7c06a84c573bdd47d871b286`
- Full audit workflow: [Run 76](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52220427324)
- Artifact ID: `18018729794`
- Artifact digest: `sha256:39903e16c30e2e58b0b78c53d8662a9ece15cee9a507ae4015b99617af9dcc67`
- Workflow conclusion: success. Static tests, LLVM installation, pinned IPA hash verification, disassembly/audit, and artifact upload passed.

## Actual raw-byte scan

The framework second-hop target list contains four addresses:
- `0x78eda2c`
- `0x78edccc`
- `0x78edf5c`
- `0x8ef07a4`

The scanner found exactly one aligned raw-byte candidate:
- Target: `0x8ef07a4`
- Width: 4 bytes
- Framework file offset: `0xc6a0a9c`
- Bytes: `a407ef08`

No raw 8-byte matches were found. The other three targets had no aligned raw 32-bit or 64-bit matches.

## Interpretation and limits

This is not yet a confirmed function-pointer reference. The scan searches aligned little-endian absolute byte values only. It does not decode chained fixups, pointer authentication, relative/compressed pointers, or instruction-encoded address materialization. The first artifact also did not map file offsets to Mach-O segments/sections, so the location cannot yet be classified as executable code, constant data, or another region.

The single hit is worth investigating because `0x8ef07a4` is in the selected second-hop address set and was previously identified in the MarketplaceKit caller chain. However, the byte match alone does not establish that it is a live function pointer or prove a runtime call path.

## Follow-up engineering

A parser was added to map raw candidate file offsets to thin arm64 Mach-O segment and section ranges. Synthetic tests cover section mapping and unsupported input. This extension encountered escaping/newline defects during initial CI integration; those defects have been corrected in subsequent commits, but the corrected parser still requires a successful CI run and a new full IPA artifact before any segment/section mapping result can be claimed.

## Compatibility status

No compatibility shim or patched IPA was produced. No iOS 15/16 device installation, launch, or feature validation was performed. Actual compatibility completion remains iOS 15: 0%; iOS 16: 0%.
