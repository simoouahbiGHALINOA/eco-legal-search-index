import tempfile
import unittest
from pathlib import Path

from eco_legal_search_index import EcoLegalSearchIndexStore


class LegalSearchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database = Path(self.temp_dir.name) / "search.sqlite3"
        self.store = EcoLegalSearchIndexStore(self.database)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def index(self, document_id: str, matter_id: str, title: str, content: str) -> None:
        self.store.index_document(
            document_id=document_id,
            matter_id=matter_id,
            case_id="CASE-1",
            title=title,
            content=content,
        )

    def test_title_aware_ranking_and_matter_filter(self) -> None:
        self.index("DOC-1", "MAT-1", "Contract breach claims", "A short filing.")
        self.index("DOC-2", "MAT-1", "Correspondence", "Contract breach remedies discussed.")
        self.index("DOC-3", "MAT-2", "Contract breach", "Other matter.")

        results = self.store.search("contract breach", matter_id="MAT-1")

        self.assertEqual([item["document_id"] for item in results], ["DOC-1", "DOC-2"])
        self.assertGreater(results[0]["score"], results[1]["score"])
        self.assertEqual(results[0]["matched_terms"], ["contract", "breach"])

    def test_update_replaces_old_term_postings(self) -> None:
        self.index("DOC-1", "MAT-1", "Initial", "confidentiality agreement")
        self.index("DOC-1", "MAT-2", "Amended", "discovery response")

        self.assertEqual(self.store.search("confidentiality"), [])
        results = self.store.search("discovery", matter_id="MAT-2")
        self.assertEqual([item["document_id"] for item in results], ["DOC-1"])
        self.assertEqual(results[0]["title"], "Amended")

    def test_query_and_record_validation(self) -> None:
        with self.assertRaisesRegex(ValueError, "document_id"):
            self.store.index_document(
                document_id="../bad",
                matter_id="MAT-1",
                title="Valid title",
                content="Valid content",
            )
        with self.assertRaisesRegex(ValueError, "searchable term"):
            self.store.index_document(
                document_id="DOC-1",
                matter_id="MAT-1",
                title="---",
                content="...",
            )
        with self.assertRaisesRegex(ValueError, "non-empty"):
            self.store.search("   ")
        with self.assertRaisesRegex(ValueError, "limit"):
            self.store.search("filing", limit=0)

    def test_unicode_case_folding_and_stable_tie_break(self) -> None:
        self.index("DOC-B", "MAT-1", "Résumé", "The MOTION was filed.")
        self.index("DOC-A", "MAT-1", "Résumé", "The motion was filed.")

        results = self.store.search("MOTION")

        self.assertEqual([item["document_id"] for item in results], ["DOC-A", "DOC-B"])
        self.assertEqual(results[0]["matched_terms"], ["motion"])
        self.assertTrue(results[0]["snippet"])


if __name__ == "__main__":
    unittest.main()
