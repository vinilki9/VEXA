#!/usr/bin/env python3
"""Read-only audit of existing MBTiles; Python 3, no third-party dependencies."""
import argparse
import json
from pathlib import Path
import sqlite3


def inspect(path):
    with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True) as db:
        meta = dict(db.execute('SELECT name,value FROM metadata'))
        layers = json.loads(meta.get('json', '{}')).get('vector_layers', [])
        fields = {layer['id']: sorted(layer.get('fields', {})) for layer in layers}
        tables = {row[0] for row in db.execute('SELECT name FROM sqlite_master WHERE type IN (\'table\',\'view\')')}
        nonempty = lambda name: name in tables and db.execute(f'SELECT 1 FROM {name} LIMIT 1').fetchone() is not None
        return {'file': path.name, 'bytes': path.stat().st_size, 'format': meta.get('format'),
                'bounds': meta.get('bounds'), 'zoom': [meta.get('minzoom'), meta.get('maxzoom')],
                'layers_and_declared_fields': fields,
                'has_tiles': nonempty('tiles'), 'embedded_glyphs': nonempty('vexa_glyphs'),
                'address_index_tables_nonempty': all(nonempty(t) for t in ('vexa_places','vexa_terms')),
                'road_graph_tables_nonempty': all(nonempty(t) for t in ('vexa_nodes','vexa_edges'))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    args = parser.parse_args()
    paths = sorted(args.directory.glob('*.mbtiles'))
    if not paths:
        parser.error('No .mbtiles files found')
    result = []
    for path in paths:
        try:
            result.append(inspect(path))
        except Exception as exc:
            result.append({'file': path.name, 'error': str(exc)})
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return int(any('error' in row for row in result))

if __name__ == '__main__':
    raise SystemExit(main())
