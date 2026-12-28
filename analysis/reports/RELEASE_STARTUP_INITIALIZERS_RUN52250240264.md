# Startup initializer and Objective-C load audit (Run 52250240264)

Date: 2026-12-28  
Input: pinned Release v1.0.0 IPA, ChatGPT 1.2026.342, SHA-256
`cee7a761ba17d570b27a7551db10a3e1e37803cd7c06a84c573bdd47d871b286`.

Workflow: [Run 52250240264](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52250240264)  
Commit: `102c6a94cce277d0bd5412fd974f68da4a03d72b`.

## Startup metadata inventory

The successful full startup trace reported:

| Image | Static initializer entries | Non-lazy Objective-C class slots |
|---|---:|---:|
| Main executable | 0 | absent |
| ChatGPT.framework | 7 | 5 |
| OpenAIXPlat.framework | 26 | 18 |

The main executable has no recognized static initializer section in this audit. The two embedded frameworks do have static initializer entries, and the framework images contain 23 non-lazy Objective-C classes whose `+load` implementations were resolved: 5 in ChatGPT.framework and 18 in OpenAIXPlat.framework.

This places framework initialization and Objective-C `+load` work on the pre-application-code startup path. The counts do not identify the final chained-rebase targets of every `__mod_init_func` slot, nor do they prove that each initializer reaches a missing API.

## Relevant `+load` observations

- ChatGPT.framework contains `ODCConversionService +load` at VM address `0x9aeb640`.
- OpenAIXPlat contains `OAIChatGPTApplicationNativeChatGPTApplicationModuleFactoryImpl +load` at `0x12b284`, alongside Valdi module-factory and converter-registration classes.
- The disassembly of `ODCConversionService +load` shows calls to helper stubs at `0x9bfe1a0` and `0x9bf33fc`, followed by an indirect call through the global slot `0xd3ba470`.
- The chained fixup for `0xd3ba470` resolves to the strong bind `_objc_release` from `/usr/lib/libobjc.A.dylib`. Therefore this particular indirect call is an Objective-C runtime release call, not evidence that ODC's `+load` invokes AppIntents, ActivityKit, FinanceKit, MarketplaceKit, or Observation.

This is a useful narrowing result: an indirect call previously worth investigating is now identified as an ordinary Objective-C runtime binding. It must not be misclassified as a missing-framework call.

## Target-specific dependency graph

The same successful run reported affected iOS binaries by target OS:

- iOS 15.0: 12 binaries have direct strong dependencies on missing system frameworks.
- iOS 16.2: 9 binaries have direct strong dependencies on missing system frameworks.

For the primary app process images:
- iOS 15: the main executable strongly loads AppIntents, ActivityKit, and libswiftObservation; ChatGPT.framework strongly loads all five audited targets; OpenAIXPlat strongly loads libswiftObservation.
- iOS 16.2: the main executable and OpenAIXPlat strongly load libswiftObservation; ChatGPT.framework strongly loads FinanceKit, MarketplaceKit, and libswiftObservation.

The graph also identifies affected app extensions and the FinanceKit background-delivery extension. These extensions are separate executable entry points; they are not proof that every extension is loaded during ordinary app launch, but they must be considered if the goal is full package compatibility rather than only the main app.

## Interpretation and limits

1. Strong `LC_LOAD_DYLIB` dependencies remain the primary dyld blockers. An availability check in application code cannot run before the loader resolves a strong dependency.
2. Framework static initializer and Objective-C `+load` counts establish early initialization surfaces, not that every path fails on iOS 15/16.
3. The ODC slot result clears one indirect-call false lead, but the remaining constructor targets and callback dispatches still require resolution.
4. The pinned IPA still declares `MinimumOSVersion 18.0`; changing that metadata alone cannot repair missing symbols, ABI differences, or unsupported runtime behavior.
5. No compatibility patch or device launch is claimed by this audit.

## Next gate

Resolve the chained rebase targets for every initializer slot in ChatGPT.framework and OpenAIXPlat, map each target into `__text`, and disassemble the resolved functions. Correlate their call edges and global binds with the missing-system framework imports. Only after a safe, bounded compatibility seam is identified should a duplicate IPA be patched.
