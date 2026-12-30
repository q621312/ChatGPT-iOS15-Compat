# Assets.car decoding pipeline

Date: 2026-12-30
Target input: public v1.1 release asset `ChatGPT.ipa`
Expected SHA-256: `cc09b625c47e0757d34181809b1ead015d14c678b2f1569c499f75c04e7d5c43`

## Why this pipeline exists

The local analysis host does not include Apple's private CoreUI framework or `assetutil`. The previous inventory found 40 compiled `Assets.car` catalogs but could only inspect selected string tables. The next useful step is to decode catalog metadata and extract original SVG RAWD resources rather than infer their contents from strings.

The workflow uses `devcxm/carfile-go` v0.8.0, a pure-Go CoreUI catalog parser with a Linux release binary and support for metadata JSON and raw resource extraction. It is pinned to a specific version. The workflow downloads the public v1.1 IPA and verifies its SHA-256 before processing; it never modifies, signs, rebuilds or republishes the IPA.

## Reproducible extraction

- `scripts/extract_assets_car.py` extracts all `Assets.car` files byte-for-byte while preserving their bundle-relative paths and writes a SHA-256 manifest.
- `.github/workflows/decode-assets-car.yml` is manually triggered from GitHub Actions.
- For every catalog, the workflow emits `catalog.json` metadata and attempts raw extraction of SVG renditions.
- The result is uploaded as the `chatgpt-v1.1-assets-car-analysis` workflow artifact for 14 days.

Run the local extraction helper with:

```sh
python scripts/extract_assets_car.py ChatGPT.ipa extracted-catalogs/
```

The hosted workflow can be started from the repository's Actions tab by selecting **Decode ChatGPT Assets.car** and choosing **Run workflow**.

## Interpretation limits

The third-party decoder is not Apple's `assetutil`. A successful parse is evidence that this parser understood the relevant catalog structures; it is not a guarantee that every rendition or codec is supported. The workflow preserves parser errors in its run logs and uploads catalog metadata/raw extraction output. SVGs embedded as RAWD data should be copied byte-for-byte; bitmap renditions may be unsupported or represented differently.

The output still needs a follow-up analysis pass to:
1. search catalog metadata and extracted raw payloads for SVG and symbol assets;
2. identify exact SVG transform groups and compare them with Encore's matcher;
3. map asset names to the composer/menu/settings UI components;
4. only then implement a narrowly scoped standalone preprocessing strategy.

No visual or runtime compatibility conclusion is drawn from the extraction alone.


## First hosted decoder execution

The first hosted run verified the public IPA checksum and extracted all 40 catalogs. The pinned `carfile-go v0.8.0` installation succeeded, and the metadata pass successfully parsed the large `ChatGPT.framework/Assets_Assets.bundle/Assets.car` catalog. Its raw SVG-filter pass reported 4,898 extracted items for that catalog, while a later small feature catalog had no matching `*.svg` rendition and returned a non-zero status. This was a no-match handling issue, not an IPA checksum or decoder-install failure.

The workflow was adjusted to continue when an individual catalog has no SVG matches, retaining the metadata JSON already generated for that catalog. The next run is expected to complete the remaining 40-catalog scan and publish its artifact. The first run did not upload an artifact because the shell stopped on the no-match return code.
