# Release v1.0.0 API xref/caller correlation — Run 25

- Audited artifact: `ChatGPT_1.2026.342.ipa`
- Release: `v1.0.0`
- Expected SHA-256 verified by workflow: `cee7a761ba17d570b27a7551db10a3e1e37803cd7c06a84c573bdd47d871b286`
- Workflow: [Run 25](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52140226348)
- Static checks: [Run 226](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52140226310)

## Execution result

The complete GitHub Actions audit job succeeded, including pytest, pinned IPA download and SHA-256 verification, chained-import parsing, bind-site xref scanning, function-boundary attribution, direct-caller indexing, and address-based correlation.

| Image | Disassembled instructions | Direct BL branches | BL mnemonic count | Unattributed BL |
|---|---:|---:|---:|---:|
| Main executable | 94,775 | 19,578 | 19,578 | 0 |
| ChatGPT.framework | 40,811,847 | 10,661,293 | 10,661,293 | 0 |

The equality of `direct_bl_count` and `bl_mnemonic_count` confirms that the prior diagnostic mismatch is resolved for both actual release binaries.

## Xref-to-function attribution and caller joins

| Image | API xrefs attributed to functions | Xref-bearing functions | Functions with direct BL callers | Caller edges | Caller-record joins |
|---|---:|---:|---:|---:|---:|
| Main executable | 99/99 | 92 | 34 | 141 | 92/92 |
| ChatGPT.framework | 76/76 | 45 | 18 | 36 | 45/45 |

No xref-bearing function was left without a function label, and no function address was unmatched in the caller join.

## Compatibility implications

### iOS 15

The main executable directly imports and references AppIntents, ActivityKit, and `libswiftObservation`. AppIntents is not a single optional symbol: the observed import surface includes intent metadata/types and provider/entity-related APIs. A compatibility layer would need to account for both dyld load-time resolution and any metadata/registration paths. Merely lowering `MinimumOSVersion` or deleting load commands is unsafe and is not a compatibility fix.

### iOS 16.2

AppIntents and ActivityKit exist on this target, but the release still has hard missing-library concerns around FinanceKit, MarketplaceKit, and `libswiftObservation`. The framework scan found a much smaller xref surface for FinanceKit and MarketplaceKit than the broad AppIntents surface in the main executable. These are better candidates for the next focused investigation, but caller edges alone do not establish that those paths are unreachable or safe to stub.

## Limits

- Function labels are stripped addresses (for example, `sub_...`), not source-level names.
- A direct `BL` edge is not proof of runtime execution, startup reachability, or feature optionality.
- This is static analysis of the pinned release binary, not a patched binary or device test.
- No iOS 15/16 compatible IPA has been produced or launched as part of this run.

## Next engineering step

Preserve the per-function symbol/caller join as a downloadable Actions artifact, then use the exact symbol sets and address clusters to prioritize API-specific initialization/registration paths. Any proposed compatibility shim must be validated against actual loader behavior and a device launch before compatibility progress is credited.
