# Composer Done Accessory — Implementation and Static Validation

**Date:** 2026-12-30  
**Target:** ChatGPT 1.2026.342 / Encore v1.1 / iOS 16.2 / iPhone 12 mini  
**Scope:** P0 keyboard dismissal control only. No IPA build or device test was performed.

## Runtime evidence used

The user-provided ChatGPTInputDiagnostics.log recorded ten keyboard presentation events. Nine first responders were instances of the NSKVONotifying_ChatGPTMessageInputUI.MessageInputUITextView dynamic subclass whose superclass is ChatGPTMessageInputUI.MessageInputUITextView; the remaining responder was a separate Valdi text-selection view. All ten reported inputAccessoryView == nil.

This supports limiting the patch to the confirmed composer class rather than all text views or responders.

## Implementation

Added runtime/ChatGPTDoneAccessory.m.

- Resolves only ChatGPTMessageInputUI.MessageInputUITextView.
- Verifies the target is a UITextView subclass; if unavailable, it logs and installs no fallback.
- Adds an override for inputAccessoryView on that class only.
- Calls the original getter first and preserves any non-nil accessory returned by the app.
- When the original getter returns nil, lazily creates and associates one UIToolbar per composer responder.
- Adds a system Done item. Its action calls resignFirstResponder on the weakly referenced responder only.
- Does not change Return-key behavior, send-message methods, text contents, or draft state.
- Uses system dynamic background and label colors on iOS 13+.

The accessory's action proxy holds a weak responder reference to avoid a responder-toolbar retain cycle.

## Validation

GitHub Actions run 52779152118 completed successfully:

- Python syntax compilation: passed.
- Existing Mach-O patcher unit tests: passed.
- New Done-accessory source safety tests: passed.
- Apple iOS SDK compile: passed.
- Output confirmed arm64 Mach-O dynamic library.
- Dependencies limited to UIKit, Foundation, Objective-C runtime, and libSystem/CoreFoundation.
- Load command reports minimum iOS 16.0.

Run: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52779152118

## Remaining gates

- The compiled dylib was a temporary validation output only; it was not added to an IPA.
- No device runtime test has been performed. In particular, confirm the Objective-C class lookup and getter override execute in the installed app.
- Acceptance testing remains: initial focus, single visible Done button, Done dismissal, empty/non-empty draft preservation, Chinese Pinyin composition, English typing, repeated open/close, and conversation switching.
- The current Encore v1.1 package is an iOS 16 target; this implementation's compile minimum is iOS 16.0 and does not establish iOS 15 support.

## Current status

**Implementation:** source added.  
**Compile and static validation:** passed.  
**IPA integration:** not started.  
**iPhone 12 mini runtime verification:** pending.  
**Fix status:** not yet confirmed fixed until device testing passes.
