import csv
import hashlib
from pathlib import Path

from django.test import SimpleTestCase

from translator.knowledge import DEFAULT_KB, load_knowledge, sentence_strength, strength_spans


FIXTURE = Path(__file__).parent / "fixtures" / "strength_11991c.csv"


def kb():
    return load_knowledge()


class KnowledgeTests(SimpleTestCase):
    def test_fixture_strengths(self):
        k = kb()
        rows = list(csv.DictReader(FIXTURE.open(encoding="utf-8")))
        assert len(rows) == 35
        wrong = [(r["req_id"], r["expected"], sentence_strength(r["sentence"], k), r["sentence"][:80])
                 for r in rows if sentence_strength(r["sentence"], k) != r["expected"]]
        assert wrong == []

    def test_loads_version_and_fingerprint(self):
        k = kb()
        assert k.version == 8
        assert k.sha256 == hashlib.sha256(DEFAULT_KB.read_bytes()).hexdigest()

    def test_upper_case_words(self):
        assert sentence_strength("Parts SHALL NOT be cadmium plated.", kb()) == "Mandatory"

    def test_whole_words_only(self):
        assert sentence_strength("The shallow cavity is mayonnaise-free.", kb()) == "Descriptive"

    def test_strength_spans(self):
        text = "Lead shall not be used; zinc may be used."
        found = {(text[a:b], s) for a, b, s in strength_spans(text, kb())}
        assert ("shall not", "Mandatory") in found
        assert ("may", "Permissive") in found

    def test_with_overrides_moves_word(self):
        k = kb().with_overrides({"Mandatory": ["shall", "must", "will"]})
        assert sentence_strength("The contractor will provide drawings.", k) == "Mandatory"
        declarative = next(s for s in k.strengths if s.name == "Declarative")
        assert "will" not in declarative.words

    def test_preferred_is_recommended(self):
        k = kb()
        assert sentence_strength("Planetary or epicyclic gearing is preferred to worm gearing.", k) == "Recommended"
        assert sentence_strength("Stainless springs are preferred where conductivity is not needed.", k) == "Recommended"

    def test_override_unknown_strength_rejected(self):
        with self.assertRaisesRegex(ValueError, "unknown strength"):
            load_knowledge().with_overrides({"mandatory": ["shall", "must", "will"]})

    def test_override_cannot_drop_shall_or_must(self):
        with self.assertRaisesRegex(ValueError, "shall"):
            load_knowledge().with_overrides({"Mandatory": ["will"]})
        kb = load_knowledge().with_overrides({"Mandatory": ["shall", "must", "will"]})
        assert "will" not in kb.strength("Declarative").words

    def test_knowledge_from_bytes(self):
        from translator.knowledge import DEFAULT_KB, knowledge_from_bytes
        k = knowledge_from_bytes(DEFAULT_KB.read_bytes())
        assert (k.version, k.sha256) == (load_knowledge().version, load_knowledge().sha256)
