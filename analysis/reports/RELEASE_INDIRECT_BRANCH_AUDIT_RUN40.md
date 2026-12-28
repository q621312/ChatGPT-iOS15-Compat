# Release v1 indirect-branch audit — Run 40

- Workflow: [Run 40](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52204516643)
- Commit: `8d5902abf8356fdaa7c4039aef3a45cc7d9f290e`
- Artifact: `release-v1-symbol-xref-caller-audit` (artifact ID `18014007469`)
- Input: pinned Release v1 IPA, SHA-256 checked by workflow.

## Global indirect-branch inventory

| Image | Instructions | BLR | BR | Total |
|---|---:|---:|---:|---:|
| ChatGPT.framework | 40,811,847 | 392,525 | 65,702 | 458,227 |
| Main executable | 94,775 | 1,084 | 253 | 1,337 |

## Selected unresolved paths

### iOS 16 framework hop-2 targets

- Target functions: 4
- Functions containing indirect branches: 2
- Function `0x78eda2c`: 3 BLR sites (`0x78edb44`, `0x78edbcc`, `0x78edbdc`), all through register x9/x8.
- Function `0x78edf5c`: 3 BLR sites (`0x78edf98`, `0x78edfac`, `0x78edfb8`), all through x8.
- Other two targets: no BLR/BR found in their function bodies.

### iOS 15 AppIntents hop-3 targets

- Target functions: 20
- Functions containing indirect branches: 1
- Function `0x100056c60`: 90 BLR sites, no BR sites.
- Other 19 targets: no BLR/BR found in their function bodies.

The `0x100056c60` function is a high-priority reverse-engineering target because earlier hop-2 evidence showed it upstream of multiple AppIntents-related functions. Its 90 indirect calls make register/dataflow inspection materially more useful than extending direct-BL-only tracing.

## Interpretation limits

This scanner inventories indirect branch instructions within selected function boundaries. It does not resolve the runtime value of the branch register, prove a target address, or distinguish Swift witness-table dispatch from Objective-C/runtime callbacks. In particular, a BLR count is not a count of calls to AppIntents, FinanceKit, or MarketplaceKit.

The framework-wide totals demonstrate that indirect dispatch is common in the binary. The selected-function findings narrow where to inspect next but do not prove launch criticality, reachability, or safe shim boundaries.

## Next investigation

1. Preserve instruction neighborhoods and register definitions before each selected BLR site.
2. Trace x8/x9/x16 and other branch registers to GOT slots, function pointers, Swift witness tables, or Objective-C dispatch stubs.
3. Cross-correlate those sites with the exact missing-framework bind slots and initialization paths.
4. Only then design weak-linking or runtime compatibility shims, followed by signed IPA and real-device launch tests.

## Compatibility completion

This is static binary analysis only. No patched IPA has been produced, and no iOS 15 or iOS 16.2 device installation/launch has been validated. Actual OS compatibility completion remains **0%**.
