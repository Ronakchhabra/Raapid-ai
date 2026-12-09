"""Local PHI detection and redaction with Presidio. Nothing is sent anywhere, and values are never logged."""

from __future__ import annotations

import threading

from pydantic import BaseModel

from app.config import Settings

ENTITIES = ["PERSON", "MRN", "DATE_OF_BIRTH", "PHONE_NUMBER", "EMAIL_ADDRESS", "US_SSN"]
_DATE = r"(?:\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|[A-Z][a-z]+ \d{1,2},? \d{4})"


class PhiEntity(BaseModel):
    type: str
    start: int
    end: int
    score: float


class PhiDetector:
    def __init__(self, settings: Settings) -> None:
        self.threshold = settings.phi_score_threshold
        self._engines = None
        self._lock = threading.Lock()

    def _load(self):
        with self._lock:
            if self._engines is None:
                from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer
                from presidio_analyzer.nlp_engine import NlpEngineProvider
                from presidio_anonymizer import AnonymizerEngine

                nlp = NlpEngineProvider(
                    nlp_configuration={
                        "nlp_engine_name": "spacy",
                        "models": [{"lang_code": "en", "model_name": "en_core_web_sm"}],
                    }
                ).create_engine()
                analyzer = AnalyzerEngine(nlp_engine=nlp, supported_languages=["en"])
                analyzer.registry.add_recognizer(
                    PatternRecognizer(
                        supported_entity="MRN",
                        patterns=[
                            Pattern("synthetic-mrn", r"\bSYN-\d{6}\b", 0.95),
                            Pattern("labelled-mrn", r"\bMRN[:#]?\s*(?=[A-Z-]*\d)[A-Z0-9-]{4,}\b", 0.85),
                        ],
                    )
                )
                # A date counts as a date of birth only next to a birth cue, so visit dates are not flagged.
                analyzer.registry.add_recognizer(
                    PatternRecognizer(
                        supported_entity="DATE_OF_BIRTH",
                        patterns=[Pattern("dob", rf"(?i:\b(?:DOB|date of birth|born(?: on)?))[:\s]*{_DATE}", 0.9)],
                    )
                )
                # The small NER model misses some names, so a clinical cue next to a capitalised pair also counts.
                name = r"[A-Z][a-z]+(?:[ ]+[A-Z]\.)?[ ]+[A-Z][A-Za-z'-]+"
                analyzer.registry.add_recognizer(
                    PatternRecognizer(
                        supported_entity="PERSON",
                        name="CuedNameRecognizer",
                        global_regex_flags=0,  # case matters: names are capitalised
                        patterns=[
                            Pattern("name-before-mrn", rf"\b{name}(?=[,;]?\s*\(?MRN\b)", 0.7),
                            Pattern("name-after-cue", rf"(?<=\b[Pp]atient ){name}\b|(?<=\bPt: ){name}\b", 0.7),
                        ],
                    )
                )
                # A stated name counts in any capitalisation. It outscores the NER model, so the whole name is redacted.
                stated = r"[a-z][a-z'-]+(?:[ ]+(?!(?:and|but|can|what|please|i|the|a|so|of|in|from)\b)[a-z][a-z'-]+)?"
                analyzer.registry.add_recognizer(
                    PatternRecognizer(
                        supported_entity="PERSON",
                        name="StatedNameRecognizer",
                        patterns=[
                            Pattern("my-name-is", rf"(?i)(?<=\bmy name is ){stated}", 0.9),
                            Pattern("patient-name-is", rf"(?i)(?<=\bpatient name is ){stated}", 0.9),
                        ],
                    )
                )
                self._engines = (analyzer, AnonymizerEngine())
        return self._engines

    def detect(self, text: str) -> list[PhiEntity]:
        """Entities at or above the threshold, without overlaps (the stronger match wins)."""
        analyzer, _ = self._load()
        found = analyzer.analyze(text=text, language="en", entities=ENTITIES, score_threshold=self.threshold)
        # The small spaCy model tags codes such as "N18.4" as people; names do not contain digits.
        found = [r for r in found if r.entity_type != "PERSON" or not any(c.isdigit() for c in text[r.start : r.end])]
        kept: list[PhiEntity] = []
        for r in sorted(found, key=lambda r: (-r.score, r.start - r.end)):
            if all(r.end <= k.start or r.start >= k.end for k in kept):
                kept.append(PhiEntity(type=r.entity_type, start=r.start, end=r.end, score=round(r.score, 2)))
        return sorted(kept, key=lambda e: e.start)

    def entity_types(self, text: str) -> list[str]:
        return sorted({e.type for e in self.detect(text)})

    def redact(self, text: str, entities: list[PhiEntity] | None = None) -> str:
        from presidio_analyzer import RecognizerResult

        entities = self.detect(text) if entities is None else entities
        _, anonymizer = self._load()
        results = [RecognizerResult(e.type, e.start, e.end, e.score) for e in entities]
        return anonymizer.anonymize(text=text, analyzer_results=results).text
