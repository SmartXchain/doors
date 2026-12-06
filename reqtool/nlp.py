"""spaCy loader. The model is installed locally; nothing is downloaded."""
from __future__ import annotations

from functools import lru_cache

import spacy
from spacy.language import Language

MODEL = "en_core_web_sm"


@lru_cache(maxsize=1)
def get_nlp() -> Language:
    return spacy.load(MODEL, exclude=["ner"])
