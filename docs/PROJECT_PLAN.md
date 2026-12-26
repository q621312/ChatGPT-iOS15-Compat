# Project Plan

## Objective
Investigate whether the native ChatGPT iOS application can be made compatible with iOS 15 and iOS 16 while preserving its native architecture and core behavior. A browser wrapper is outside the success criteria.

## Phases
1. Reproducible inventory: record IPA metadata privately; inventory Mach-O executables and frameworks; capture architectures, minimum OS versions, SDK versions, install names, rpaths, and linked frameworks.
2. API/runtime compatibility: classify strong and weak links; identify APIs unavailable on iOS 15/16; distinguish load-time blockers from optional paths; inspect Swift runtime assumptions.
3. Minimal native proof of concept: select one isolated, legally permissible experiment and validate it independently.
4. Feature validation: test launch, authentication, conversations, text input, streaming, attachments, voice, notifications, memory, performance, and stability.

## Build policy
- Static validation may run on pushes and pull requests.
- Expensive Apple-platform builds must be manually triggered.
- Do not clear caches without evidence of invalidation.
- Do not start builds merely because files changed.

## Evidence policy
Every finding must identify the affected binary/framework, observed load command or symbol, tool and command, target OS, confidence, and next experiment. A changed deployment target is not proof of API or runtime compatibility.