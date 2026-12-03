import json
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from transport_catalog import apply, catalogue_rows, merge_terminals


class TransportCatalogueTest(unittest.TestCase):
    def test_public_catalogue(self):
        rows = catalogue_rows()
        self.assertEqual(len(rows), 108)
        self.assertEqual(len({r['sourceId'] for r in rows}), 108)
        self.assertEqual(sum(not r['coordinateExact'] for r in rows), 3)
        self.assertTrue(all('достав' not in r['address'].lower() for r in rows))
        self.assertEqual(sum(r['city'] == 'Екатеринбург' for r in rows), 2)
        self.assertTrue(all(r['phone'] and r['email'] for r in rows))

    def test_merge_preserves_all_existing_fields_and_duplicates_by_city(self):
        rows = catalogue_rows()
        old = [{'carrier': 'magic', 'city': 'Москва', 'custom': {'keep': True}}]
        merged = merge_terminals(old, rows)
        self.assertEqual(merged[:1], old)
        self.assertEqual(merge_terminals(merged, rows), merged)
        self.assertEqual(len(merged), 109)

    def test_persistent_merge_backups_and_second_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / 'modules/transport'
            folder.mkdir(parents=True)
            target = folder / 'terminals-data.json'
            original = '[{"carrier":"energy","custom":"unchanged"}]'
            target.write_text(original)
            self.assertEqual(apply(tmp)['added'], 108)
            self.assertEqual(apply(tmp)['added'], 0)
            self.assertEqual(json.loads(target.read_text())[0], {'carrier': 'energy', 'custom': 'unchanged'})
            self.assertEqual((folder / 'terminals-before-tsap-2026-12-03.json').read_text(), original)

    def test_missing_runtime_data_fails_safely(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(RuntimeError):
                apply(tmp)
            self.assertFalse((Path(tmp) / 'modules/transport/terminals-data.json').exists())

    def test_invalid_coordinates_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows = catalogue_rows()
            rows[0]['lat'] = None
            path = Path(tmp) / 'invalid.json'
            path.write_text(json.dumps({'terminals': rows}))
            with self.assertRaises(ValueError):
                catalogue_rows(path)


if __name__ == '__main__':
    unittest.main()
