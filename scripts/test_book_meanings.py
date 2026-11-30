# -*- coding: utf-8 -*-
"""Book-specific gloss regression, using isolated study records."""
import json
import os
import shutil
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

import test_order_change as fixtures
from ui_test_support import Sandbox, set_nottest
from entries import meaning
import book_meanings


DATA = fixtures.ROOT / "data"


class BookMeaningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = next(entry for entry in json.loads((DATA / "bank.json").read_text(encoding="utf-8"))
                          if entry["w"] == "yield")
        cls.profiles = book_meanings.load(DATA)

    def test_load_safely_handles_missing_or_invalid_asset(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / book_meanings.FILENAME
            self.assertEqual(book_meanings.load(directory), {})
            path.write_text('not JSON', encoding="utf-8")
            self.assertEqual(book_meanings.load(directory), {})
            path.write_text(json.dumps({"schema": 1, "profiles": {
                "general": {"yield": "收益", "rank": 0}, "cet": []}}), encoding="utf-8")
            self.assertEqual(book_meanings.load(directory), {"general": {"yield": "收益"}})

    def test_book_routing_and_fallback(self):
        app = fixtures.app_main
        general = self.profiles["general"]
        for book_id, expected in (("cet4-all", "cet"), ("cet6-dg", "cet"),
                                  ("gaokao-all", "highschool"), ("mba", "finance")):
            self.assertEqual(book_meanings.profile_for(app.bk.get(book_id)), expected)
        styled = book_meanings.apply(self.source, {}, general)
        self.assertEqual(meaning(styled), general["yield"])
        self.assertEqual(styled["raw"], self.source["raw"])
        self.assertEqual(styled["w"], self.source["w"])
        self.assertNotEqual(meaning(self.source), meaning(styled))

    def test_contextual_gloss_reaches_brush_catalog_and_choice(self):
        app = fixtures.app_main
        set_nottest(True)
        for book_id, profile in (("cet6-dg", "cet"), ("mba", "finance")):
            self.assertIn("yield", app.bk.words(book_id))
            expected = self.profiles[profile]["yield"]
            for mode in ("brush", "choice"):
                with self.subTest(book=book_id, mode=mode), ExitStack() as stack:
                    sandbox = Sandbox(app, "book-meaning")
                    stack.enter_context(patch.dict(os.environ, {"VOCABAPP_DATA_DIR": sandbox.dir}))
                    stack.enter_context(patch.object(app, "DATA", sandbox.dir))
                    stack.enter_context(sandbox)
                    shutil.copyfile(DATA / book_meanings.FILENAME, sandbox.path(book_meanings.FILENAME))
                    others = [dict(entry, w="fixturevocab" + entry["w"]) for entry in fixtures.WORDS]
                    Path(sandbox.path("bank.json")).write_text(
                        json.dumps([self.source] + others, ensure_ascii=False), encoding="utf-8")
                    progress = fixtures.fixture(book=book_id, study_mode=mode)
                    progress["cursors"] = {book_id: 0}
                    progress["orders"] = {book_id: {"mode": "seq", "seed": 42}}
                    sandbox.reset(progress, {"mode": "normal", "w": 520, "h": 430})
                    card = sandbox.new_card(show=True)
                    sandbox.pump(fixtures.APP)
                    self.assertEqual(fixtures.current(card), ("new", "yield"))
                    self.assertEqual(card.meaning.text(), expected)
                    if mode == "choice":
                        item = card.choice_question
                        self.assertEqual(item["options"][item["correct"]], expected)
                    self.assertEqual(card.bank_map["yield"], self.source)
                    card.open_catalog(book_id, "settings")
                    self.assertEqual(card.catalog.model.meaning_for_row(0), expected)
                    self.assertTrue(sandbox.verify_real())
                self.assertFalse(sandbox.errors)


if __name__ == "__main__":
    unittest.main()
