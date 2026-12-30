#!/usr/bin/env python3
"""Conservatively bake Encore's supported SF Symbol SVG group transform into path data."""
from __future__ import annotations

import re
from typing import Any

_GROUP = re.compile(r'(<g id="s")\s+transform="matrix\(([^)"]+)\)"')
_GROUP_TAG = re.compile(r"</?g\b[^>]*>")
_VIEWBOX = re.compile(r'viewBox="0 0 ([^"]+)"')
_PATH_D = re.compile(r'\sd="([^"]*)"')
_NUMBER = re.compile(r'[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?')


def _matching_group_end(svg: str, start: int) -> tuple[int | None, int | None]:
    """Return the opening-tag end and matching closing-tag start for a <g>."""
    first = _GROUP_TAG.search(svg, start)
    if first is None or first.start() != start or first.group(0).startswith("</"):
        return None, None
    if first.group(0).rstrip().endswith("/>"):
        return first.end(), first.end()
    depth = 1
    for token in _GROUP_TAG.finditer(svg, first.end()):
        tag = token.group(0)
        if tag.startswith("</"):
            depth -= 1
            if depth == 0:
                return first.end(), token.start()
        elif not tag.rstrip().endswith("/>"):
            depth += 1
    return None, None


def _bake_path_data(path_data: str, matrix: list[float]) -> str:
    p = 0
    command = ""
    index = 0
    out: list[str] = []
    a, _, _, d, e, f = matrix
    while p < len(path_data):
        char = path_data[p]
        if char.isspace() or char == ",":
            p += 1
            continue
        if char.isalpha() and char not in "eE":
            command = char
            p += 1
            index = 0
            out.append(command)
            continue
        match = _NUMBER.match(path_data, p)
        if not match:
            p += 1
            continue
        value = float(match.group(0))
        p = match.end()
        relative = command.islower()
        kind = command.upper()
        tx = 0.0 if relative else e
        ty = 0.0 if relative else f
        if kind == "H":
            value = a * value + tx
        elif kind == "V":
            value = d * value + ty
        elif kind == "A":
            slot = index % 7
            if slot == 0:
                value *= abs(a)
            elif slot == 1:
                value *= abs(d)
            elif slot == 5:
                value = a * value + tx
            elif slot == 6:
                value = d * value + ty
        else:
            value = a * value + tx if index % 2 == 0 else d * value + ty
        out.append(" " + format(value, ".5g"))
        index += 1
    return "".join(out)


def bake_svg(data: bytes) -> tuple[bytes | None, str]:
    """Return transformed SVG bytes only for the exact Encore-supported pattern."""
    if len(data) < 64 or len(data) > (1 << 20):
        return None, "outside_size_bounds"
    try:
        svg = data.decode("utf-8")
    except UnicodeDecodeError:
        return None, "not_utf8"
    if "-sfsymbols-" not in svg:
        return None, "missing_sfsymbols_marker"
    groups = list(_GROUP.finditer(svg))
    if not groups:
        return None, "no_matching_group"
    if len(groups) != 1:
        return None, "multiple_matching_groups"
    group = groups[0]
    values = [float(token) for token in _NUMBER.findall(group.group(2))]
    if len(values) != 6:
        return None, "invalid_matrix"
    if values[1] != 0 or values[2] != 0:
        return None, "non_axis_aligned_matrix"
    # Arc radii and rotation semantics are only handled safely for positive,
    # uniform scale plus translation. The current ChatGPT candidates satisfy it.
    if values[0] <= 0 or values[3] <= 0 or abs(values[0] - values[3]) > 1e-9:
        return None, "non_uniform_or_reflective_scale_unsupported"
    viewbox = _VIEWBOX.search(svg)
    if not viewbox:
        return None, "missing_viewbox"
    dimensions = _NUMBER.findall(viewbox.group(1))
    if len(dimensions) < 2:
        return None, "invalid_viewbox"
    height = float(dimensions[1])
    values[5] += 0.09 * height

    opening_end, closing_start = _matching_group_end(svg, group.start())
    if opening_end is None or closing_start is None:
        return None, "unbalanced_group"
    inner = svg[opening_end:closing_start]
    # Do not partially bake a group containing nested transforms: outer and inner
    # transforms do not generally commute for non-uniform scale/translation.
    if _GROUP_TAG.search(inner):
        return None, "nested_groups_unsupported"
    for path in reversed(list(_PATH_D.finditer(inner))):
        start, end = path.span(1)
        baked = _bake_path_data(path.group(1), values)
        inner = inner[:start] + baked + inner[end:]

    # Keep any other opening-tag attributes, but remove the baked transform.
    result = (
        svg[:group.start()]
        + '<g id="s"'
        + svg[group.end():opening_end]
        + inner
        + svg[closing_start:]
    )
    return result.encode("utf-8"), "baked"


def process_directory(source: str, destination: str) -> dict[str, Any]:
    from collections import Counter
    from pathlib import Path
    import json
    import shutil

    src = Path(source)
    dst = Path(destination)
    dst.mkdir(parents=True, exist_ok=True)
    status_counts: Counter[str] = Counter()
    modified = []
    svg_count = 0
    for item in sorted(src.rglob("*")):
        if item.is_dir():
            continue
        rel = item.relative_to(src)
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if item.suffix.lower() == ".svg":
            svg_count += 1
            baked, status = bake_svg(item.read_bytes())
            status_counts[status] += 1
            if baked is not None:
                target.write_bytes(baked)
                modified.append(rel.as_posix())
            else:
                shutil.copy2(item, target)
        else:
            shutil.copy2(item, target)
    manifest = {
        "source": str(src),
        "destination": str(dst),
        "svg_count": svg_count,
        "baked_count": len(modified),
        "status_counts": dict(sorted(status_counts.items())),
        "modified_files": modified,
        "limitations": [
            "This reproduces the supported Encore SVG path-transform subset for offline asset preparation.",
            "It does not rewrite Assets.car or integrate the transformed files back into an IPA.",
            "It does not visually verify rendering or prove a target UI consumes each SVG.",
            "Only one matching group with an axis-aligned scale/translation matrix and no nested groups is transformed; unsupported files are copied unchanged.",
        ],
    }
    (dst / "svg-bake-manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return manifest


if __name__ == "__main__":
    import argparse
    import json

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source")
    parser.add_argument("destination")
    args = parser.parse_args()
    print(json.dumps(process_directory(args.source, args.destination), indent=2))
