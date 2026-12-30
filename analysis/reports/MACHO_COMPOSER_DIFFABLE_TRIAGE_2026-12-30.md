# Addendum — Mach-O load paths and composer/diffable symbol triage

**Artifact:** run `52766990276`, artifact `18247564703`  
**Input inspected:** nested IPA extracted from the Actions artifact

## Main executable load layout

The app executable has:

- `LC_RPATH @executable_path/Frameworks`
- `LC_RPATH /usr/lib/swift`
- `LC_LOAD_DYLIB @loader_path/Frameworks/e/EncoreApps16.dylib`

The main executable's load commands end at file offset `0x2058`; its first `__TEXT,__text` section begins at `0x14000`. This leaves approximately 8 KB between the end of the load-command table and the first text section. There is room for a small additional `LC_LOAD_DYLIB` command without shifting code or section offsets, subject to a proper Mach-O parser/writer and post-patch validation.

The core framework also loads EncoreApps16 from `@loader_path/../../Frameworks/e/EncoreApps16.dylib`. Its rpaths include `@executable_path/Frameworks` and `@loader_path/Frameworks`.

**Implementation implication:** an in-bundle Objective-C module at `Frameworks/e/ChatGPTDoneAccessory.dylib` is a technically plausible load target from the main executable via `@loader_path/Frameworks/e/ChatGPTDoneAccessory.dylib`. This has not yet been built or injected.

## Composer symbol triage

The core framework's string/reflection data contains these relevant names:

- `MessageInputUITextViewRepresentable`
- `ComposerKeyboardDismissalController`
- `MessageInputComposerTopAccessory`
- `MessageInputDismissalPart`
- `inputAccessoryView`
- `_inputAccessoryView`
- `removeInputAccessoryView`
- `setInputAccessoryView:`

This is strong evidence that the app has a UITextView-backed composer and custom keyboard/accessory handling. It does **not** identify the exact runtime text-view subclass or prove why the visible Done action is absent. A narrowly scoped UITextView accessory shim is now a more grounded candidate than a generic responder-wide patch, but the exact responder still needs confirmation.

## Diffable data-source symbol triage

The core framework imports the Swift symbol for `UICollectionViewDiffableDataSource.applySnapshotUsingReloadData` through `EncoreApps16`. EncoreApps16 re-exports `/usr/lib/swift/libswiftUIKit.dylib`, which is the iOS Swift UIKit overlay provider.

This means the crash path is not simply an absent diffable-data-source symbol that prevented dyld loading. The imported Swift overlay method is resolved through the compatibility library's re-export chain, and the crash occurs later in UIKit's internal diffing queue. That narrows the investigation but does not establish whether the cause is queue inconsistency, invalid snapshot identifiers/state, or an iOS 16 UIKit behavior defect.

Apple's queue contract remains relevant: calls to `applySnapshotUsingReloadData` must consistently use either the main queue or a background queue. The available crash excerpt does not establish which queue the app used when submitting the snapshot.

## Next engineering steps

1. Prototype a small Objective-C dylib that adds an accessory only to UITextView-backed composer input, preserving any existing accessory and leaving Return/send semantics unchanged.
2. Validate the dylib's arm64 architecture, iOS deployment target, dependent frameworks, and constructor behavior.
3. Implement and unit-test a Mach-O load-command insertion utility against a copy of this exact IPA; verify the new command, path resolution, section offsets, ZIP integrity, and all existing Encore load references.
4. Keep the new IPA build gated until static validation passes.
5. For P1, inspect the exact call path around the Swift overlay import and obtain the full exception reason before proposing a snapshot or queue patch.

No new runtime binary has been produced. These findings are static triage only.
