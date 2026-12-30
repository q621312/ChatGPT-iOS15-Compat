# Runtime Test Report — iOS 16.2 history-load crash and keyboard presentation

**Date:** 2026-12-30  
**App:** ChatGPT iOS 1.2026.342, build 48893747825  
**Device / OS:** iPhone 12 mini (iPhone13,1), iOS 16.2  
**Install context in supplied crash log:** `roots_installed: 0` (non-jailbroken runtime)

## User-observed behavior

- The patched app icon now displays correctly.
- The app exits when entering a chat and loading historical conversations.
- The keyboard still has an intermittent or failed presentation problem when attempting to bring up the input field.

## Crash-log evidence

The supplied crash report records `EXC_CRASH (SIGABRT)`, with `abort() called`. The triggered queue is `com.apple.uikit.datasource.diffing`. The last-exception backtrace includes:

- `-[UICollectionView _performDiffableUpdate:]`
- `-[_UIDiffableDataSourceViewUpdater _reloadData]`
- `-[UICollectionViewDiffableDataSource applySnapshotUsingReloadData:]`
- SwiftUI / AttributeGraph frames

The user confirms the failure occurs specifically while entering a chat and loading historical conversation content. This correlation makes collection/diffable-data-source update consistency during history rendering the first investigation target.

## What is and is not established

**Established**
- The SVG asset/icon correction is no longer the reported blocker.
- The history-load exit correlates with UIKit collection diffing in the crash stack.
- Keyboard presentation remains independently defective.

**Not established**
- The exact Objective-C exception reason is absent from the supplied log excerpt.
- No evidence yet identifies duplicate item identifiers, invalid section identifiers, inconsistent snapshots, or a particular SwiftUI/collection view owner as the root cause.
- The keyboard failure has not yet been tied to a specific API, missing symbol, input accessory implementation, or first-responder transition.
- A successful IPA packaging and CoreUI catalog validation does not demonstrate runtime compatibility.

## Investigation plan

### A. History-load crash
1. Obtain a second crash log with the full exception reason / Application Specific Information if available.
2. Compare behavior with an empty/new conversation versus a conversation with long history.
3. Determine whether the failure occurs before message rendering, during history pagination, or during collection snapshot application.
4. Inspect the relevant app/framework binary call paths and iOS 16 availability guards before proposing a binary patch.
5. Avoid speculative global UIKit method swizzling or blanket snapshot rewriting; those could hide the invariant violation or corrupt collection state.

### B. Keyboard presentation
1. Capture a separate reproduction log at the moment the composer is tapped.
2. Distinguish failure to focus the text view from failure of the keyboard window/input system to appear.
3. Inspect first-responder transitions, text-input protocol use, input accessory setup, and any newer UIKit APIs used by the composer.
4. Test initial focus, dismiss-and-reopen, switching between conversations, and long-history conversations separately.

## Current status

This report records the first device-level runtime evidence. No runtime fix is claimed. The next code change should follow identification of the responsible call path and a reproducible test case.
