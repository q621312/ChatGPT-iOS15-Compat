#!/usr/bin/env python3
"""Offline preprocessing for extracted SVGs using Encore's supported transform rule."""
from __future__ import annotations

import argparse
from encore_svg_baker import process_directory


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_directory")
    parser.add_argument("output_directory")
    args = parser.parse_args()
    result = process_directory(args.source_directory, args.output_directory)
    print(f"SVG files: {result['svg_count']}; baked: {result['baked_count']}")
    for status, count in result["status_counts"].items():
        print(f"  {status}: {count}")


if __name__ == "__main__":
    main()
