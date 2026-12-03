#!/usr/bin/env python3
"""Apply small, checked source edits without replacing Driver or shared files.

Usage: python tools/fix82_additive/apply.py --project C:\\VEXA\\TEST [--apply]
Without --apply, validates every change and prints a dry run.
"""

import argparse
import re
from pathlib import Path

FILES = {
    "driver_map.diff": "android/driver/app/src/main/java/ru/vexa/driver/DriverMap.kt",
    "offline_map.diff": "android/shared/vexa-map-offline/src/main/java/ru/vexa/offline/OfflineMbtilesServer.kt",
}


def hunks(diff):
    current = None
    for line in diff.splitlines(keepends=True):
        if line.startswith("@@ "):
            if current is not None:
                yield current
            current = []
        elif current is not None and line[:1] in (" ", "-", "+"):
            current.append(line)
    if current is not None:
        yield current


def unique_position(lines, fragment):
    positions = [i for i in range(len(lines) - len(fragment) + 1)
                 if lines[i:i + len(fragment)] == fragment]
    return positions[0] if len(positions) == 1 else None


def checked_edit(source, diff, name):
    lines = source.splitlines(keepends=True)
    changed = False
    for index, hunk in enumerate(hunks(diff), start=1):
        old = [line[1:] for line in hunk if line.startswith((" ", "-"))]
        new = [line[1:] for line in hunk if line.startswith((" ", "+"))]
        if not old or not new or old == new:
            raise ValueError(f"{name}: invalid hunk {index}")
        position = unique_position(lines, old)
        if position is None:
            if unique_position(lines, new) is not None:
                continue  # Already applied to this section.
            raise ValueError(f"{name}: hunk {index} differs from known source; no files changed")
        lines[position:position + len(old)] = new
        changed = True
    return "".join(lines), changed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True, help="Root containing the android directory")
    parser.add_argument("--apply", action="store_true", help="Write after all changes pass validation")
    args = parser.parse_args()
    project = args.project.expanduser().resolve()
    pending = []
    for diff_name, relative in FILES.items():
        path = project / relative
        if not path.is_file():
            parser.error(f"Missing {path}; pass the project root containing android/")
        raw = path.read_bytes()
        if raw.startswith(b"\xef\xbb\xbf"):
            parser.error(f"Unexpected UTF-8 BOM in {path}; no files changed")
        original = raw.decode("utf-8")
        diff = (Path(__file__).parent / diff_name).read_text(encoding="utf-8")
        try:
            updated, changed = checked_edit(original, diff, relative)
        except ValueError as error:
            parser.error(str(error))
        pending.append((path, raw, updated.encode("utf-8"), changed))
        print(f"{'UPDATE' if changed else 'ALREADY APPLIED'} {relative}")
    if not args.apply:
        print("Dry run passed. Repeat with --apply to edit these files in place.")
        return
    written = []
    try:
        for path, original, updated, changed in pending:
            if changed:
                path.write_bytes(updated)
                written.append((path, original))
    except Exception:
        for path, original in reversed(written):
            path.write_bytes(original)
        raise
    print("Applied. Existing files were edited in place; no complete Driver file was supplied.")


if __name__ == "__main__":
    main()
