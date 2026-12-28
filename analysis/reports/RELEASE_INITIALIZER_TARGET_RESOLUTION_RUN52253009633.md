# Static initializer target resolution — Run 52253009633

Date: 2026-12-28  
Input: Release v1.0.0, ChatGPT 1.2026.342  
Pinned IPA SHA-256: `cee7a761ba17d570b27a7551db10a3e1e37803cd7c06a84c573bdd47d871b286`

## Result

The new `scripts/audit_initializer_targets.py` resolves compact `__init_offsets` entries to executable text addresses. Run 52253009633 completed successfully on commit `229db13e042d4f585f7906ec261b4137ceceeb21`.

| Image | Initializer entries | Resolved into `__TEXT,__text` | Unresolved |
|---|---:|---:|---:|
| Main executable | 0 | 0 | 0 |
| ChatGPT.framework | 7 | 7 | 0 |
| OpenAIXPlat.framework | 26 | 26 | 0 |
| **Total** | **33** | **33** | **0** |

All 33 entries use `__init_offsets`; all are classified `resolved-text`. This is stronger than a section count: each encoded relative offset maps into an executable text range. It is still static metadata evidence, not proof that every initializer executes on a particular OS/device.

## What this establishes — and what it does not

- The framework initializer table is structurally valid and all entries have concrete code targets.
- This result does not establish whether those functions call AppIntents, ActivityKit, FinanceKit, MarketplaceKit, or Observation APIs.
- It does not establish reachability after dyld load, successful app launch, or feature behavior.
- The existing missing-system-framework audit remains the immediate loader blocker: these dependencies are strong load commands, not merely weak symbol references.

## Evidence artifact

Workflow: [Run 52253009633](https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52253009633)  
Commit: [229db13](https://github.com/q621312/ChatGPT-iOS15-Compat/commit/229db13e042d4f585f7906ec261b4137ceceeb21)

The run's JSON artifact included `startup-initializers.json`. Inspection found that the writer had appended the two literal characters `\\n` instead of a newline, making that file invalid JSON despite the scan succeeding. The writer is now corrected to emit a real newline, and a regression test verifies that the output parses with the standard JSON parser. A subsequent workflow run must confirm the corrected artifact end-to-end.

## Next engineering boundary

The next pass must disassemble the 33 resolved initializer targets and identify direct calls, indirect dispatch, Objective-C registration, and references to compatibility-sensitive imports. Do not weaken dylib load commands or generate a patched IPA until each missing dependency has a defensible safe replacement/guard strategy.
