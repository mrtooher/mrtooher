#!/usr/bin/env python3
"""
Finds and removes duplicate photos in a directory by comparing file hashes.
Usage: python remove_duplicate_photos.py <directory> [--dry-run]
"""

import argparse
import hashlib
import os
import sys
from collections import defaultdict
from pathlib import Path

PHOTO_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tiff", ".tif", ".webp", ".heic", ".heif"}


def file_hash(path: Path, chunk_size: int = 65536) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(chunk_size):
            h.update(chunk)
    return h.hexdigest()


def find_duplicates(directory: Path) -> dict[str, list[Path]]:
    hashes: dict[str, list[Path]] = defaultdict(list)
    for root, _, files in os.walk(directory):
        for name in files:
            path = Path(root) / name
            if path.suffix.lower() in PHOTO_EXTENSIONS:
                hashes[file_hash(path)].append(path)
    return {h: paths for h, paths in hashes.items() if len(paths) > 1}


def remove_duplicates(duplicates: dict[str, list[Path]], dry_run: bool) -> int:
    removed = 0
    for paths in duplicates.values():
        # Keep the first occurrence, remove the rest
        keeper, *copies = sorted(paths)
        print(f"  keeping:  {keeper}")
        for copy in copies:
            print(f"  removing: {copy}")
            if not dry_run:
                copy.unlink()
            removed += 1
    return removed


def main() -> None:
    parser = argparse.ArgumentParser(description="Remove duplicate photos from a directory.")
    parser.add_argument("directory", help="Directory to scan")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be deleted without deleting")
    args = parser.parse_args()

    directory = Path(args.directory)
    if not directory.is_dir():
        print(f"Error: '{directory}' is not a directory.", file=sys.stderr)
        sys.exit(1)

    print(f"Scanning '{directory}'...")
    duplicates = find_duplicates(directory)

    if not duplicates:
        print("No duplicate photos found.")
        return

    print(f"Found {len(duplicates)} duplicate group(s):\n")
    removed = remove_duplicates(duplicates, args.dry_run)
    action = "Would remove" if args.dry_run else "Removed"
    print(f"\n{action} {removed} duplicate file(s).")


if __name__ == "__main__":
    main()
