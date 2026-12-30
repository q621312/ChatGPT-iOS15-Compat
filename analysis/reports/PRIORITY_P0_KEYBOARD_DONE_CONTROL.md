# Priority Fix: Add a reliable Done control to the ChatGPT composer keyboard

**Priority:** P0 for the next runtime patch  
**Target first:** iOS 16.2 / iPhone 12 mini / ChatGPT 1.2026.342  
**Observed state:** On a fresh app launch, the keyboard opens normally, but the user reports that there is no Done control to dismiss it.

## Scope and acceptance criteria

This task is specifically to restore an obvious, reliable keyboard-dismiss action. It is separate from the history-loading crash.

Acceptance criteria on the target device:

1. Tapping the composer presents the normal system keyboard.
2. A clearly visible **Done** control is present above the keyboard (input accessory toolbar), without covering the composer.
3. Tapping Done dismisses the keyboard and leaves the current draft unchanged.
4. Done works with Chinese Pinyin composition, English input, empty draft, and non-empty draft.
5. Reopening the keyboard after Done works repeatedly.
6. The accessory does not duplicate after switching conversations or rebuilding the composer view.
7. The send action remains separate; Done must not send the message or insert a newline.

## Technical direction

Prefer an accessory toolbar attached to the actual first-responder text input view. UIKit documents `inputAccessoryView` as the view displayed above the system keyboard when a responder becomes first responder. A right-aligned Done button can call `resignFirstResponder()` on the active input view.

Do not assume the composer is a `UITextField`: a multiline chat composer is likely to use a text view or a SwiftUI text-input bridge. Identify the actual runtime responder class first. If it is a `UITextView`, changing `returnKeyType` alone is not a sufficient substitute: the Return key can be used for newline entry, and the product requirement is a distinct Done control.

Potential implementation order:

1. Inspect the runtime view/responder hierarchy when the composer is focused and record the concrete class, superclass chain, and existing `inputAccessoryView`.
2. If the app already has a composer accessory implementation hidden behind a newer API, identify the availability guard and patch only that guard/path.
3. Otherwise prototype a narrow Objective-C runtime shim for the concrete responder class that supplies one accessory toolbar, with a weak reference to the active responder and a Done action that resigns it.
4. Ensure the toolbar is created once per responder lifecycle and does not interfere with input composition, selection, dictation, or accessibility.
5. Build a test IPA only after static checks pass; then run the acceptance matrix on iOS 16.2.

## Constraints and risks

- The public repository currently contains sanitized reports and build workflows, not the proprietary ChatGPT source or a source-level composer implementation.
- No code patch or runtime fix is claimed by this report.
- A blanket swizzle of all `UIResponder` subclasses is too broad and may affect search fields, login forms, and extension UI. Prefer the concrete composer responder.
- Do not globally force `returnKeyType = .done` on every text input.
- Keep the history-load `UICollectionViewDiffableDataSource` crash as a separate P1 investigation; do not combine both fixes into one untraceable patch.

## Reference

Apple UIKit documentation states that `inputAccessoryView` is displayed above the standard keyboard when the responder becomes first responder, and that `returnKeyType` changes the visible Return-key label but does not by itself define the app's custom Done behavior.
