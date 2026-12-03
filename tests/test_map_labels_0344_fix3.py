import importlib.util
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
ROOT = Path(__file__).resolve().parents[1]
COMMON = ROOT / 'android/shared/vexa-map-offline/src/main/java/ru/vexa/offline'
spec = importlib.util.spec_from_file_location('audit', ROOT/'VEXA_MAP/tools/inspect_local_mbtiles.py')
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)

class MapLabels(unittest.TestCase):
    def test_readonly_metadata_audit(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/'central.mbtiles'
            with sqlite3.connect(p) as db:
                db.execute('CREATE TABLE metadata(name,value)')
                db.execute('CREATE TABLE tiles(tile_data)')
                db.execute('INSERT INTO tiles VALUES (?)', (b'test',))
                db.executemany('INSERT INTO metadata VALUES (?,?)', [('format','pbf'),('json',json.dumps({'vector_layers':[{'id':'housenumber','fields':{'housenumber':'String'}}]}))])
            before = p.read_bytes()
            result = audit.inspect(p)
            self.assertEqual(result['layers_and_declared_fields'], {'housenumber':['housenumber']})
            self.assertTrue(result['has_tiles'])
            self.assertFalse(result['road_graph_tables_nonempty'])
            self.assertEqual(before,p.read_bytes())
    def test_wiring(self):
        s = (COMMON/'OfflineMbtilesServer.kt').read_text()
        for token in ('LocalMapGlyphs.range(start)', 'LocalMapGlyphs.FONT_STACK', 'house-numbers', 'poi-labels', 'water-labels', 'street-labels', 'place-labels', 'symbol-placement', '127.0.0.1'):
            self.assertIn(token,s)
        self.assertNotIn('if (pack.labelsAvailable) style.put',s)
        g = (COMMON/'LocalMapGlyphs.kt').read_text()
        for token in ('Typeface.create("sans-serif"','paint.hasGlyph', 'BORDER = 3','sint(5, bounds.left)', 'sint(6, -bounds.top)', 'size > 12'):
            self.assertIn(token,g)
        self.assertNotIn('http',g)

if __name__ == '__main__': unittest.main()
