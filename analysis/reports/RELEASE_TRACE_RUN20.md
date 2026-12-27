# Release startup trace — Run 20

Date: 2026-12-27
Repository: q621312/ChatGPT-iOS15-Compat
Pinned input: ChatGPT_1.2026.342.ipa
SHA-256: cee7a761ba17d570b27a7551db10a3e1e37803cd7c06a84c573bdd47d871b286

## Execution status

The three trace runs for commits ccd8689, 28043f1, and 10bd0d3 all completed successfully. The static-check runs for these commits also passed.

- Trace run 52123713574: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52123713574
- Trace run 52123963898: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52123963898
- Trace run 52124052701: https://github.com/q621312/ChatGPT-iOS15-Compat/actions/runs/52124052701

## Confirmed GOT binding and Objective-C callsites

The chained-fixup parser resolves ChatGPT.framework GOT slot 0xd3ba430 as a non-weak bind to _objc_msgSend from /usr/lib/libobjc.A.dylib. The slot is in __DATA_CONST,__got and uses DYLD_CHAINED_PTR_64_OFFSET. The adjacent slot 0xd3ba438 resolves to _objc_msgSendSuper2.

The stub at 0x9bf3288 is an indirect branch through GOT slot 0xd3ba430:

- 0x9bf3288: adrp x16, 0xd3ba000
- 0x9bf328c: ldr x16, [x16, #0x430]
- 0x9bf3290: br x16

This establishes that calls to this stub dispatch through _objc_msgSend.

Two selector-reference callsites are now directly connected to this dispatch stub:

1. At 0x97c2e3c, the code loads selector reference at 0xd6074c8 into x1. The decoded selector is date. At 0x97c2e40 it calls 0x9bf3288. The receiver is in x0, sourced from [x21, x8]. It then calls the autoreleased-return retain helper at 0x9bf33fc.
2. At 0x987ea28, the code loads selector reference at 0xd6074d8 into x1. The decoded selector is dateFromString:. It moves x20 to x0 and x21 to x2, then at 0x987ea34 calls 0x9bf3288. This is an Objective-C message send with the dateFromString: selector and an explicit second argument.

The selector xref sweep reports 40 reads of the date selector reference (0xd607000+0x4c8), and 2 reads of dateFromString: (0xd607000+0x4d8). The sweep is static and does not establish that every xref is executed at startup.

## Interpretation and limits

This closes an important gap: the target GOT slot is not merely adjacent to an Objective-C import; it is the exact import used by the call stub, and the two cited callsites pass decoded selectors through that stub. It confirms the Objective-C dispatch identity of these callsites, not the concrete receiver class, runtime values, or whether these functions execute during launch.

The evidence is not an iOS 15/16 compatibility result. The pinned app still declares MinimumOSVersion 18.0 and has strong links to frameworks unavailable on iOS 15/16, including AppIntents and ActivityKit. Lowering plist metadata alone cannot make those APIs or binaries compatible. No IPA modification or compatibility claim is made here.

## Next analysis targets

1. Identify containing function names and call-chain/caller context for the date and dateFromString: callsites.
2. Trace the remaining selector-reference callers and nearby imports to determine whether any are startup-critical.
3. Audit strong framework dependencies and actual symbol/API references separately from weak links, then classify which barriers are load-time, launch-time, or feature-time.
4. Keep the original IPA immutable; report static evidence separately from runtime validation on real iOS 15/16 devices.
