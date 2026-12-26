# ChatGPT iOS 15/16 Compatibility Research

Research project investigating the feasibility of running the native ChatGPT iOS application on iOS 15 and iOS 16.

> **Status: research / feasibility stage.** This repository does not contain the ChatGPT app, decrypted IPA files, proprietary binaries, signing material, account data, or extracted proprietary source code. No working iOS 15/16 port is claimed.

## Goals
- Inspect app bundle metadata, Mach-O deployment targets, architectures, and linked system frameworks.
- Build an evidence-based compatibility map for iOS 15 and iOS 16.
- Separate hard blockers from potentially adaptable dependencies.
- Establish repeatable static validation before attempting any build.
- Preserve the native-app objective; a WebView or Gecko wrapper is not equivalent.

## Baseline examined
The initial research baseline is ChatGPT iOS 1.2026.342 (`com.openai.chat`), supplied separately for local analysis. The IPA itself is intentionally not stored in this public repository.

Initial inspection notes: the IPA archive passed ZIP integrity checks; the main executable was ARM64 and reported `cryptid=0`; the main executable and several important bundled binaries declared iOS 18.0 as their minimum deployment target. The app contains a large core framework and links a broad set of system frameworks. Editing `Info.plist` alone cannot lower a Mach-O deployment target or provide missing OS APIs.

These observations are preliminary and must be reproduced with tool versions and binary-level evidence before being treated as final conclusions.

## Repository layout
- `docs/` — project plan, binary findings, compatibility matrix, test strategy.
- `analysis/` — sanitized reports and analysis notes.
- `scripts/` — repeatable local inspection and validation helpers.
- `.github/workflows/` — static checks and manually triggered workflows.

## Safety and contribution boundaries
Do not commit IPA/decrypted IPA/app executables/proprietary frameworks, decompiled proprietary source, signing certificates, provisioning profiles, private keys, tokens, cookies, or personal data. Publish only original scripts, original documentation, independently written compatibility shims, and sanitized factual reports. Confirm applicable licenses and legal permissions before redistributing derived material.

## Current next steps
1. Reproduce the baseline inventory locally.
2. Record per-binary minimum OS, architecture, load commands, and strong/weak framework links.
3. Classify each iOS 18 dependency by whether it is optional, weak-linked, replaceable, or a hard blocker.
4. Define a minimal proof-of-concept before any cloud build.

Full native compatibility is a research goal, not a guaranteed outcome.

## Current research findings

The baseline inventory report is in [analysis/reports/BASELINE_1.2026.342.md](analysis/reports/BASELINE_1.2026.342.md). It records the Mach-O deployment-target inventory and a second-pass dyld binding inspection.

A read-only IPA inspector is available at `scripts/inspect_macho.py`. Run it locally against your privately held IPA:

```sh
python3 scripts/inspect_macho.py /path/to/ChatGPT_1.2026.342_ios_decrypted.ipa --json /tmp/chatgpt-ipa-inventory.json
```

Do not upload the IPA or generated private metadata to this public repository. The JSON report may contain local bundle paths and dependency names; review and sanitize it before sharing.
