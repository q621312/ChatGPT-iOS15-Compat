# Test Matrix

| Device | Target OS | Memory | Status |
|---|---|---:|---|
| iPhone 6s | iOS 15 | 2 GB | Not tested |
| iPhone 7 | iOS 15 | 2 GB | Not tested |
| iPhone 12 mini | iOS 16.2 | — | Not tested |

## Test stages
- Install: unsupported-platform rejection and install logs.
- Launch: cold/warm launch and device logs.
- Runtime: dyld missing-library/symbol errors.
- Authentication: sign-in and session persistence (redact account data).
- Conversation: open existing and create new conversations.
- Input: English/Chinese IME and repeated keyboard open/close.
- Rendering: long conversations, code, markdown, and images.
- Streaming: receive and render a response.
- Memory/stability: sustained use, memory pressure, repeated launches, crash logs.

## Result vocabulary
Not tested; Pass (with evidence); Fail (reproducible); Partial; Blocked. Successful installation or launch alone does not mean a feature passes.