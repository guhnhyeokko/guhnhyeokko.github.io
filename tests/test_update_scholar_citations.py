import importlib.util
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import yaml

SCRIPT = Path(__file__).resolve().parents[1] / "bin" / "update_scholar_citations.py"
spec = importlib.util.spec_from_file_location("citation_updater", SCRIPT)
updater = importlib.util.module_from_spec(spec)
spec.loader.exec_module(updater)


def publication(pub_id, citations=5, **kwargs):
    return {
        "author_pub_id": pub_id,
        "bib": {"title": "Example", "pub_year": "2024"},
        "num_citations": citations,
        **kwargs,
    }


class CitationUpdateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.output = Path(self.temp.name) / "citations.yml"
        self.original_data = {
            "metadata": {"last_updated": "2000-01-01"},
            "papers": {
                "old": {"title": "Example", "year": "2024", "citations": 5},
            },
        }
        self.output.write_text(yaml.safe_dump(self.original_data), encoding="utf-8")
        self.original = self.output.read_bytes()
        self.output_patch = patch.object(updater, "OUTPUT_FILE", str(self.output))
        self.output_patch.start()
        self.addCleanup(self.output_patch.stop)
        self.scholar_patch = patch.object(updater, "scholarly")
        self.scholar = self.scholar_patch.start()
        self.addCleanup(self.scholar_patch.stop)

    def fetch(self, pubs):
        self.scholar.fill.return_value = {"publications": pubs}
        updater.get_scholar_citations()

    def test_complete_response_updates_file(self):
        self.fetch([publication("old", 7), publication("new", 0)])
        data = yaml.safe_load(self.output.read_text(encoding="utf-8"))
        self.assertEqual(data["papers"]["old"]["citations"], 7)
        self.assertEqual(data["papers"]["new"]["citations"], 0)
        self.assertEqual(data["metadata"]["last_updated"], datetime.now().strftime("%Y-%m-%d"))

    def test_unchanged_response_keeps_exact_bytes(self):
        self.fetch([publication("old")])
        self.assertEqual(self.output.read_bytes(), self.original)

    def test_empty_response_keeps_exact_bytes(self):
        with self.assertRaises(ValueError):
            self.fetch([])
        self.assertEqual(self.output.read_bytes(), self.original)

    def test_partial_response_keeps_exact_bytes(self):
        with self.assertRaises(ValueError):
            self.fetch([publication("new", 7)])
        self.assertEqual(self.output.read_bytes(), self.original)

    def test_malformed_response_keeps_exact_bytes(self):
        for pubs in (
            [publication("old", None)],
            [publication("old", -1)],
            [publication("old", True)],
            [publication("", 7)],
            [publication("old"), publication("old")],
            [publication("old", 7, bib={})],
        ):
            with self.subTest(pubs=pubs), self.assertRaises(ValueError):
                self.fetch(pubs)
            self.assertEqual(self.output.read_bytes(), self.original)

    def test_network_failure_keeps_exact_bytes(self):
        self.scholar.search_author_id.side_effect = RuntimeError("network error")
        with self.assertRaises(RuntimeError):
            updater.get_scholar_citations()
        self.assertEqual(self.output.read_bytes(), self.original)

    def test_write_failure_keeps_exact_bytes(self):
        with patch.object(updater.os, "replace", side_effect=OSError("write failed")):
            with self.assertRaises(OSError):
                self.fetch([publication("old", 9)])
        self.assertEqual(self.output.read_bytes(), self.original)
        self.assertEqual(list(Path(self.temp.name).glob(".citations-*.tmp")), [])

    def test_unreadable_existing_file_is_not_overwritten(self):
        self.output.write_text("papers: [", encoding="utf-8")
        malformed = self.output.read_bytes()
        with self.assertRaises(yaml.YAMLError):
            self.fetch([publication("old", 8)])
        self.assertEqual(self.output.read_bytes(), malformed)
        self.scholar.search_author_id.assert_not_called()

    def test_missing_file_can_be_created(self):
        self.output.unlink()
        self.fetch([publication("new", 2)])
        self.assertEqual(yaml.safe_load(self.output.read_text())["papers"]["new"]["citations"], 2)


if __name__ == "__main__":
    unittest.main()
