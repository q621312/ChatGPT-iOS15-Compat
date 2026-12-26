# iOS API Compatibility — Initial Findings

## Baseline
- App version: 1.2026.342
- Bundle identifier: `com.openai.chat`
- Main architecture observed: ARM64
- Main executable minimum OS: iOS 18.0
- Reported SDK: iOS 27.2
- Core framework: `ChatGPT.framework/ChatGPT`

## Interpretation
The iOS 18.0 deployment target is a major barrier for iOS 15 and 16. Editing `Info.plist` is insufficient: Mach-O load commands and embedded frameworks declare deployment requirements independently; strong-linked frameworks or symbols absent from older iOS can block loading or fail at runtime; weak linking only helps when unavailable code paths are safely guarded; Swift runtime and ABI assumptions may impose additional constraints.

## Framework investigation queue
Initial static inventory showed references to modern frameworks including AlarmKit, FoundationModels, FinanceKit, MarketplaceKit, DeclaredAgeRange, ActivityKit, AppIntents, and VisionKit. This is an investigation queue, not proof that each is a hard startup dependency. Determine for each whether it is a load command or symbol dependency, strong- or weak-linked, its API availability, and whether the path is essential or replaceable.

## Current conclusion
Full native back-deployment from iOS 18 to iOS 15/16 is high-risk and potentially large. Feasibility cannot be established from deployment metadata alone. No compatibility claim should be accepted without reproducible load tests and feature-level validation.