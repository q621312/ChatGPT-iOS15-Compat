# Runtime Repair Feasibility — Done Accessory and History-Load Crash

**Date:** 2026-12-30  
**Target:** ChatGPT 1.2026.342, iOS 16.2, iPhone 12 mini  
**Scope:** P0 composer Done control; independent P1 history-load crash

## 1. New Encore-Lite findings

The exported-IPA documentation establishes the following:

- A patched IPA contains `EncoreApps16`, its required libraries, and `EncoreUIKit16` under `Frameworks/e`.
- The exported IPA is intended to run without the Encore package; TrollStore (or another signing tool) must sign it again.
- The exported app has no ElleKit function-hook facility when run without a jailbreak. Encore explicitly distinguishes its limited built-in Swift-runtime override/import redirection from repairs that require hooks.
- The export path has been tested by its author on an iPhone X with the package removed and `/private/var/tmp/encore-no-hooks`, but not on a non-jailbroken phone or with TrollStore.

This means the current non-jailbroken TrollStore target cannot rely on Encore's tweak injection. A custom app-specific repair would need to be linked/loaded as part of the app bundle itself, and then validated in the actual TrollStore runtime. The current repository workflow only replaces asset catalogs; it does not add such a runtime module.

## 2. P0 — Done accessory

### Candidate implementation

Prototype a small Objective-C runtime module linked into the app bundle, with these constraints:

1. Target the chat composer text responder only; do not globally alter every `UIResponder`.
2. Preserve any pre-existing `inputAccessoryView` returned by the app.
3. If the composer has no accessory, expose a compact toolbar with a right-aligned Done action.
4. Done calls `resignFirstResponder` on the active composer and must not touch the draft, submit action, or text content.
5. Do not replace the multiline Return-key behavior.
6. Ensure no duplicate accessory is created across focus cycles or conversation changes.

A per-instance dynamic subclass for the actual composer responder is a candidate to avoid broad global swizzling, but it must not be implemented until the runtime class is identified. If the composer is not a `UITextView`-family responder, this approach must be revised.

### Required evidence before a device build

- Actual responder class and superclass chain.
- Whether it already provides an accessory view.
- Whether the exported app's main executable has a usable rpath for an added in-bundle dylib, and available Mach-O header space for a load command.
- Confirmed architecture and minimum OS of the custom module.

### Acceptance tests

- First focus shows the system keyboard and one Done control.
- Done dismisses the keyboard and preserves empty/non-empty draft.
- Chinese Pinyin composition and English typing remain correct.
- Repeated focus/dismiss and conversation switching do not duplicate controls.
- Done never sends a message or inserts a newline.

## 3. P1 — History-load crash

### Evidence

The supplied crash report showed `EXC_CRASH (SIGABRT)`, queue `com.apple.uikit.datasource.diffing`, and frames including:

- `UICollectionView._performDiffableUpdate:`
- `_UIDiffableDataSourceViewUpdater._reloadData`
- `UICollectionViewDiffableDataSource.applySnapshotUsingReloadData:`
- SwiftUI / AttributeGraph

The exception reason and Application Specific Information were not present in the supplied excerpt. Therefore duplicate identifiers, invalid snapshot contents, overlapping updates, queue inconsistency, or an iOS 16 UIKit/SwiftUI compatibility defect remain hypotheses, not findings.

### API contract relevant to the investigation

Apple documents `applySnapshotUsingReloadData:` as an immediate collection reset that interrupts ongoing item animations. The method may be called on the main queue or on a background queue, but calls must use one queue consistently. This is a concrete queue-contract check, not proof that the app violated it.

### Next diagnostic steps

1. Capture a complete, untruncated crash report including `Application Specific Information`, `Last Exception Backtrace`, and any exception reason.
2. Compare opening an empty/new conversation with opening a long historical conversation.
3. Record whether the crash reproduces on every chat or only on particular histories.
4. Inspect the actual rewritten core framework for unresolved weak imports and missing runtime symbols before considering UIKit-level interception.
5. Do not globally swizzle diffable-data-source updates or silently rewrite snapshots without evidence; that could hide an invariant violation and corrupt conversation rendering.

## 4. Current status

- Static feasibility findings added.
- No Done runtime module has been implemented or injected yet.
- No history-crash binary patch has been implemented.
- No new IPA build has been started.
- The asset-only IPA workflow is not a runtime-fix workflow.

The next meaningful implementation step is to inspect the exact exported IPA that is currently installed, including `Frameworks/e`, Mach-O load commands/rpaths, and the app/framework binaries. Without that exact artifact, an injected module or load-command patch would be guesswork.
