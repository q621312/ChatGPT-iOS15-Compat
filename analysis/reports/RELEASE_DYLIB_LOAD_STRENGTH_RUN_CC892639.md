# Release v1 legacy iOS dylib-load and symbol-import strength audit

Date: 2026-12-28

## Pinned input and reproducibility

- Release: `v1.0.0`
- IPA: `ChatGPT_1.2026.342.ipa`
- SHA-256: `cee7a761ba17d570b27a7551db10a3e1e37803cd7c06a84c573bdd47d871b286`
- Workflow: [Run 52248701712](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52248701712)
- Commit: `cc892639b99bdf8b6639f2e562f3c2f08bfdfa64`
- Artifact: `release-v1-legacy-import-strength` (ID `18030113077`)
- Artifact SHA-256: `2106f0eae05184da02a7d74f90a58d4f6008a3c77c6e80027138bf7164744141`

The workflow downloaded the pinned IPA, verified its SHA-256, parsed the three primary arm64 Mach-O images, and uploaded the JSON evidence. All three images were supported by the parser; unsupported chained pointer formats = 0 and invalid import ordinals = 0.

## Critical semantic distinction

This audit records two independent mechanisms:

1. Dylib load-command strength: `LC_LOAD_DYLIB` (strong), `LC_LOAD_WEAK_DYLIB` (weak), and `LC_LAZY_LOAD_DYLIB` (deferred).
2. Per-symbol chained-import strength: the chained import record's `weak_import` bit and its actual bind-site count.

A weak symbol import does **not** make the containing dylib dependency weak. All five targeted missing-system dependencies below are loaded using `LC_LOAD_DYLIB` in each image where they occur; none is marked as a weak or deferred dylib load.

## Main executable

Total chained bind sites: 2,163.

| Missing-system dependency | Dylib load command | Strong symbol imports / bind sites | Weak symbol imports / bind sites |
|---|---|---:|---:|
| AppIntents | `LC_LOAD_DYLIB` | 312 / 315 | 45 / 45 |
| ActivityKit | `LC_LOAD_DYLIB` | 3 / 3 | 0 / 0 |
| libswiftObservation.dylib | `LC_LOAD_DYLIB` | 8 / 9 | 0 / 0 |

Each of these three dependencies has one strong dylib load command, zero weak dylib load commands, and zero deferred dylib load commands.

## ChatGPT.framework

Total chained bind sites: 132,234.

| Missing-system dependency | Dylib load command | Strong symbol imports / bind sites | Weak symbol imports / bind sites |
|---|---|---:|---:|
| AppIntents | `LC_LOAD_DYLIB` | 7 / 7 | 0 / 0 |
| ActivityKit | `LC_LOAD_DYLIB` | 67 / 95 | 1 / 1 |
| FinanceKit | `LC_LOAD_DYLIB` | 14 / 14 | 9 / 9 |
| MarketplaceKit | `LC_LOAD_DYLIB` | 8 / 8 | 0 / 0 |
| libswiftObservation.dylib | `LC_LOAD_DYLIB` | 9 / 207 | 0 / 0 |

Each of these five dependencies has one strong dylib load command, zero weak dylib load commands, and zero deferred dylib load commands.

## OpenAIXPlat.framework

Total chained bind sites: 14,202.

| Missing-system dependency | Dylib load command | Strong symbol imports / bind sites | Weak symbol imports / bind sites |
|---|---|---:|---:|
| libswiftObservation.dylib | `LC_LOAD_DYLIB` | 8 / 8 | 0 / 0 |

This dependency has one strong dylib load command, zero weak dylib load commands, and zero deferred dylib load commands.

## Compatibility implications

- **iOS 16.2:** the main executable itself has a strong `LC_LOAD_DYLIB` dependency on `libswiftObservation.dylib`. `ChatGPT.framework` additionally has strong load commands for FinanceKit, MarketplaceKit, and libswiftObservation.
- **iOS 15:** the main executable itself has strong load commands for AppIntents, ActivityKit, and libswiftObservation. `ChatGPT.framework` has strong load commands for all five missing-system dependencies.
- FinanceKit's 9 weak symbol imports and ActivityKit's 1 weak symbol import do not remove the strong library-load requirement. A weak-symbol flag alone cannot make a missing dylib loadable.
- The main executable's strong dependencies are a direct loader-risk finding, not merely a feature-use hypothesis. A missing strong dylib can prevent the image from loading before application-level feature guards execute.
- The ChatGPT.framework findings are also hard loader risks whenever that image is loaded. This static audit does not independently establish the exact moment that framework is loaded in the app's launch sequence.

## What this proves and what it does not

Proved by this run:
- All three target Mach-O images were parsed successfully.
- The chained import tables and bind sites were decoded without unsupported pointer formats or invalid import ordinals.
- The targeted missing-system dependencies use strong `LC_LOAD_DYLIB` commands, not weak or deferred dylib load commands.
- The per-symbol strong/weak import counts and bind-site counts are measured from the pinned IPA.

Not proved:
- This is not an iOS 15/16 runtime launch test.
- It does not prove every imported symbol is executed.
- It does not establish a safe patch by changing a load command alone.
- It does not provide a compatible IPA or establish successful device installation.

## Next engineering gate

Before modifying the release binary, trace each strong dependency through the image's initializer and startup paths, identify which imports are reachable from mandatory initialization, and distinguish optional feature code from runtime/compiler support. Any prototype patch must preserve the original IPA and be validated on a duplicate, then checked with dyld/load-command and bind-site audits before device testing.

## Exact install-name verification (Run 9d3b1108)

A follow-up run preserved and checked each exact install name, rather than reporting only its basename.

| Image | Dependency | Exact install name |
|---|---|---|
| Main executable | AppIntents | `/System/Library/Frameworks/AppIntents.framework/AppIntents` |
| Main executable | ActivityKit | `/System/Library/Frameworks/ActivityKit.framework/ActivityKit` |
| Main executable | libswiftObservation | `/usr/lib/swift/libswiftObservation.dylib` |
| ChatGPT.framework | AppIntents | `/System/Library/Frameworks/AppIntents.framework/AppIntents` |
| ChatGPT.framework | ActivityKit | `/System/Library/Frameworks/ActivityKit.framework/ActivityKit` |
| ChatGPT.framework | FinanceKit | `/System/Library/Frameworks/FinanceKit.framework/FinanceKit` |
| ChatGPT.framework | MarketplaceKit | `/System/Library/Frameworks/MarketplaceKit.framework/MarketplaceKit` |
| ChatGPT.framework | libswiftObservation | `/usr/lib/swift/libswiftObservation.dylib` |
| OpenAIXPlat.framework | libswiftObservation | `/usr/lib/swift/libswiftObservation.dylib` |

These are absolute system install names, not `@rpath` references to app-embedded copies. The dependency cannot be made available on an older OS merely by renaming an app-bundled framework. The exact-path artifact was produced by workflow [Run 52248966437](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52248966437), commit `9d3b110836d54ae3f85ef5f216322f0bd06aaeb6`, artifact ID `18030782438`, SHA-256 `f8ba538acc8bf060cdd24c3112cd74d25892e1e5dc6282d9412f750c8fd1d116`.

The exact-path follow-up does not change the original import counts. It strengthens the loader-risk conclusion: the affected install names point to OS locations that do not exist on the target legacy systems.