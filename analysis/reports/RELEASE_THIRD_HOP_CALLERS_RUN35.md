# Release v1 third-hop caller audit — Run 35

- Workflow run: [52203316466](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52203316466)
- Audited input: pinned Release v1 IPA, verified by the existing workflow.
- Commit under test: `a761bd421049b12c3b0f299916f57088dce45aab`
- Artifact: `release-v1-symbol-xref-caller-audit` (artifact ID `18014260210`)

## Third-hop main executable results

| Metric | Result |
|---|---:|
| Third-hop target functions | 20 |
| Targets with direct BL callers | 0 |
| Direct caller edges | 0 |
| Instructions scanned | 94,775 |
| BL mnemonics | 19,578 |
| Direct BLs attributed to functions | 19,578 |
| Unattributed BLs | 0 |
| Function starts | 7,690 |

All 20 third-hop targets were resolved as function addresses, but none had a direct `BL` caller in the main executable. This is a boundary of the current direct-call graph, not proof that the functions are unreachable, dead, optional, or irrelevant to launch.

## Interpretation and limits

The AppIntents path now has three layers of direct-call tracing, but static direct-call edges alone cannot resolve Swift witness-table dispatch, function pointers, Objective-C dynamic dispatch, registration-driven callbacks, or calls originating outside the scanned image. A zero-caller result must not be used as evidence that an API can safely be stubbed or removed.

The earlier framework analysis also found no direct `BL` callers for four second-hop FinanceKit/MarketplaceKit-related targets. The next investigation should therefore focus on indirect branch sites (`BLR`/`BR`), pointer provenance, Swift metadata/witness tables, Objective-C selectors, and initialization/registration paths. Runtime launch and feature testing remain necessary before designing compatibility shims.

## Compatibility status

This report is static reverse-engineering evidence only. It does not contain a patched IPA and does not establish successful installation or launch on iOS 15 or iOS 16.2. Actual OS compatibility completion remains **0%** until a patched build is installed and verified on target devices.