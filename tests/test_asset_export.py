import csv
import io
import unittest
from unittest.mock import patch

from game_intelligence.reports import render


class AssetExportTests(unittest.TestCase):
    def test_csv_preserves_evidence_and_unknown_semantics(self):
        row = {"name": "角色,雪人.png", "type": "png", "locator": "assets/snow.png",
               "bytes": 120, "count_basis": "archive_entry", "physical_count": 1,
               "semantic_count": "unknown", "family": "unknown", "variant": "unknown",
               "production_hours": "unknown", "notes": "压缩包条目，不等于独立美术资产",
               "source_evidence_id": "evidence_1", "input_sha256": "a" * 64}
        with patch("game_intelligence.analysis.asset_rows", return_value=[row]):
            content, mime, filename = render({"project": {"id": "p1"}}, "assets_csv")
        self.assertTrue(content.startswith("\ufeff"))
        data = list(csv.DictReader(io.StringIO(content.lstrip("\ufeff"))))
        self.assertEqual(data[0]["name"], row["name"])
        self.assertEqual(data[0]["source_evidence_id"], "evidence_1")
        self.assertEqual(data[0]["semantic_count"], "unknown")
        self.assertEqual(data[0]["physical_count"], "1")
        self.assertEqual(mime, "text/csv; charset=utf-8")
        self.assertEqual(filename, "assets-p1.csv")

    def test_spreadsheet_formulas_are_exported_as_text(self):
        values = ["=HYPERLINK(\"https://example.invalid\")", "+1", "-2", "@SUM(A1)", "\t=1", "  =1"]
        with patch("game_intelligence.analysis.asset_rows", return_value=[{"name": v} for v in values]):
            content, _, _ = render({"project": {"id": "p1"}}, "assets_csv")
        data = list(csv.DictReader(io.StringIO(content.lstrip("\ufeff"))))
        self.assertEqual([r["name"] for r in data], ["'" + v for v in values])

    def test_empty_inventory_has_headers(self):
        content, _, _ = render({"project": {"id": "p1"}, "evidence": []}, "assets_csv")
        reader = csv.DictReader(io.StringIO(content.lstrip("\ufeff")))
        self.assertIn("count_basis", reader.fieldnames)
        self.assertEqual(list(reader), [])


if __name__ == "__main__":
    unittest.main()
