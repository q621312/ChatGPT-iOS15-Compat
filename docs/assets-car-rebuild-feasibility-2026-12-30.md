# Assets.car rebuild feasibility — ChatGPT 1.2026.342

Date: 2026-12-30
Target: user-supplied ChatGPT 1.2026.342 IPA
Observed target catalog metadata: CoreUI 1011, deployment platform version 18.0
Status: tool selection / compatibility gate; no catalog has been rebuilt or substituted.

## Executive finding

A credible round-trip candidate now exists: theacrat/scar, a pure-Rust Assets.car decompiler/compiler. Its upstream README explicitly documents SVG/raw-data decode and re-encode, preserving untouched assets byte-for-byte, and a decompile/compile round-trip corpus validated with Apple's assetutil. It is substantially closer to the required operation than the already-used carfile-go, which is an extractor/parser and does not expose a catalog writer in its documented API.

However, scar's format documentation says its empirically verified corpus is from CoreUI 974/975-era catalogs. The ChatGPT target catalogs identified in this project are CoreUI 1011. Therefore, upstream claims do not establish that scar can safely round-trip this target catalog. It is a candidate for a controlled smoke test, not an approved production rewriter.

## Candidate comparison

| Tool | Relevant capability | Important limitation for this target |
|---|---|---|
| devcxm/carfile-go v0.8.0 | Parses and exports renditions, raw payloads, and catalog metadata; already used successfully in hosted extraction. | Documented API is read/extract-oriented; no writer/repack API is documented. Do not attempt to synthesize a CAR from its extracted files without a writer. |
| theacrat/scar | Decompiles and recompiles Assets.car; documents SVG/raw-data re-encoding, byte-identical preservation of untouched assets, and catalog round-trip tests. | AGPL-3.0-or-later; upstream format evidence focuses on CoreUI 974/975, while target is CoreUI 1011. Its claims need validation on this exact catalog version. |
| xtool-org/AssetKit | Clean-room .xcassets compiler; documents CoreUI 970 output and SVG rasterization/preserved-vector support. | Rebuilding a full catalog from extracted .xcassets risks dropping unsupported data, rendition fanout, internal references, and original rendition identity. Its documented output target (970) is not a direct match for target 1011. Not selected for surgical patching. |

## Source-level inspection at an immutable upstream revision\n\nThe upstream source was inspected at commit `5b77611275909a2a05a6b57511d843485f4311e7` (Cargo package version `0.5.4`, license `AGPL-3.0-or-later`). The CLI exposes `info`, `decompile`, and `compile`. The compile implementation rebuilds the BOM, CARHEADER, EXTENDED_METADATA, KEYFORMAT, FACETKEYS, BITMAPKEYS and RENDITIONS structures from its manifest. Its `Content::Data` path reads the edited SVG file and writes a RAWD payload using the manifest's LZFSE flag; this is the concrete code path needed for a vector asset edit. The manifest also retains the original CoreUI version and unknown rendition TLVs.\n\nThis source inspection confirms that the project has a real writer and an SVG/raw-data re-encode path; it does not establish that every CoreUI 1011-only field is modeled or preserved. The compiler reconstructs catalog-level structures from its manifest rather than copying the original CAR byte-for-byte, so the full unchanged-round-trip comparison remains mandatory.\n\nPinned source reference: https://github.com/theacrat/scar/tree/5b77611275909a2a05a6b57511d843485f4311e7\n\n## Why scar is the leading candidate, but not yet safe

Upstream scar documents:
- decompile and compile round-trip workflow.
- SVG/raw-data assets are decoded and re-encoded.
- Unedited assets are passed through byte-identically.
- Unknown/exotic payloads are preserved verbatim.
- Apple's assetutil accepts rebuilt catalogs in its reported test corpus.

Those are exactly the properties needed for a narrow edit of the five ChatGPT symbol families. Its license is AGPL-3.0-or-later; this repository must not copy scar source code into its own tree without a separate licensing decision. Invoking a pinned external tool in an isolated workflow is a distinct integration choice, but the tool's license and distribution obligations still need review before shipping any derivative workflow or binary.

## Required smoke-test gates before any catalog rewrite

1. Use the inspected immutable revision `5b77611275909a2a05a6b57511d843485f4311e7` (Cargo 0.5.4); verify the fetched source/archive checksum before the workflow uses it.
2. Build/run it in a disposable GitHub Actions workspace; do not add its source to this repository.
3. Run scar info on the exact CoreUI 1011 app-level catalog and the ChatGPT framework catalog.
4. Run decompile → compile with no edits; require successful parse and compare the full asset/rendition census, all catalog metadata, and payload bytes for every rendition.
5. Re-open the rebuilt catalog with both scar and the existing carfile-go parser; on macOS, additionally require Apple's assetutil --info to parse it.
6. Only after an unchanged round-trip passes, edit a disposable copy of one target SVG rendition and rebuild. Verify only that exact rendition changes, all sibling variants and all unrelated renditions remain byte-identical, and the output can be parsed again.
7. Compare the SVG XML after decode/re-encode to ensure the path baker's result is actually stored as the intended RAWD/LZFSE payload, not converted to a bitmap or dropped.
8. Keep the original IPA and all original .car files immutable. No IPA replacement, signing, or device install is authorized by this research stage.

## Scope of the proposed first test

Start with the smallest catalog containing the target five symbols, then the larger ChatGPT framework catalog. Test one exact rendition first, not all 45 vector renditions. The 45 app-level target vector renditions previously identified (nine per symbol) are candidates only; first confirm how the decompiler names and maps each logical rendition to its physical record.

The target CoreUI 1011 catalog may contain newer structures unknown to scar. Any parser warning, dropped rendition, changed unknown TLV, changed internal link, altered rendition census, or failure to parse with Apple's tools is a hard stop.

## Decision

- carfile-go: retain as the independent read-only inventory/parser.
- scar: investigate as a disposable, version-gated round-trip/repack candidate.
- AssetKit: do not use to rebuild the full original catalog for this surgical patch.
- No production asset patching until the CoreUI 1011 unchanged-round-trip gate passes.

## Upstream references

- scar README and command/support matrix: https://github.com/theacrat/scar
- scar binary format notes: https://github.com/theacrat/scar/blob/main/docs/FORMAT.md
- carfile-go v0.8.0 API: https://pkg.go.dev/github.com/devcxm/carfile-go@v0.8.0
- AssetKit README: https://github.com/xtool-org/AssetKit

This document records tool feasibility, not a successful rebuild or an iOS runtime fix.
