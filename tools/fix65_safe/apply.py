#!/usr/bin/env python3
"""Safely add the selected VEXA Driver changes to the existing project."""
import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def hunks(diff):
    current = None
    for line in diff.splitlines(keepends=True):
        if line.startswith('@@ '):
            if current is not None:
                yield current
            current = []
        elif current is not None and line[:1] in (' ', '-', '+'):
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
        old = [line[1:] for line in hunk if line.startswith((' ', '-'))]
        new = [line[1:] for line in hunk if line.startswith((' ', '+'))]
        if not old or not new or old == new:
            raise ValueError(f'{name}: invalid hunk {index}')
        position = unique_position(lines, old)
        if position is None:
            if unique_position(lines, new) is not None:
                continue
            raise ValueError(f'{name}: hunk {index} differs; no files changed')
        lines[position:position + len(old)] = new
        changed = True
    return ''.join(lines), changed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, required=True, help='Root containing android/')
    parser.add_argument('--apply', action='store_true', help='Write only after every check succeeds')
    args = parser.parse_args()
    root = args.project.expanduser().resolve()
    manifest = json.loads((HERE / 'manifest.json').read_text(encoding='utf-8'))
    pending = []
    for entry in manifest:
        path = root / entry['path']
        if entry['kind'] == 'edit':
            if not path.is_file():
                parser.error(f'Missing {path}; no files changed')
            raw = path.read_bytes()
            if raw.startswith(b'\xef\xbb\xbf'):
                parser.error(f'Unexpected UTF-8 BOM in {path}; no files changed')
            diff = (HERE / entry['data']).read_text(encoding='utf-8')
            try:
                result, changed = checked_edit(raw.decode('utf-8'), diff, entry['path'])
            except ValueError as error:
                parser.error(str(error))
            updated = result.encode('utf-8')
        else:
            updated = (HERE / entry['data']).read_bytes()
            raw = path.read_bytes() if path.exists() else None
            if raw is not None and raw != updated:
                parser.error(f'{path} already exists with different content; no files changed')
            changed = raw is None
        pending.append((path, raw, updated, changed))
        print(f"{'UPDATE' if changed else 'ALREADY APPLIED'} {entry['path']}")
    if not args.apply:
        print('Dry run passed. Repeat with --apply.')
        return
    written = []
    try:
        for path, old, updated, changed in pending:
            if changed:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(updated)
                written.append((path, old))
    except Exception:
        for path, old in reversed(written):
            if old is None:
                path.unlink()
            else:
                path.write_bytes(old)
        raise
    print('Applied in place; no complete existing Driver source file was distributed.')


if __name__ == '__main__':
    main()
