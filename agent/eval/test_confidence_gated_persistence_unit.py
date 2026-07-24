"""Regression test for Final feedback ("unsupported facts made visible"): fields the VLM can't
confidently extract must never be silently persisted to OpenEMR as established fact. Before this,
persist_lab_results/persist_intake_facts wrote every extracted field regardless of confidence.

No live FHIR, no network -- FhirClient/get_medications/get_allergies/the actual POST helpers are all
monkeypatched.
"""
from __future__ import annotations

from app import ingestion as ingestion_module
from app.ingestion import CONFIDENCE_THRESHOLD, persist_intake_facts, persist_lab_results
from app.schemas import AllergyEntry, Citation, IntakeFormExtraction, LabPdfExtraction, LabResultField, MedicationEntry

_DOC_CITATION = Citation(source_type="document", source_id="doc-1")


def _lab_result(**overrides) -> LabResultField:
    base = {
        "test_name": "Hemoglobin A1c", "value": "7.4", "unit": "%", "reference_range": None,
        "collection_date": None, "abnormal_flag": False, "confidence": 0.9, "citation": _DOC_CITATION,
    }
    base.update(overrides)
    return LabResultField(**base)


def test_a_low_confidence_lab_result_is_not_persisted(monkeypatch):
    posts = []
    monkeypatch.setattr(ingestion_module.httpx, "post", lambda url, **kwargs: (posts.append(kwargs.get("json")), None)[1])

    extraction = LabPdfExtraction(results=[_lab_result(confidence=CONFIDENCE_THRESHOLD - 0.1)])

    result = persist_lab_results("tok", "1", 34, extraction, "corr-1")

    assert posts == []  # never posted -- no confident results left to send
    assert result["skipped"] is True
    assert result["skipped_low_confidence"] == [{"test_name": "Hemoglobin A1c", "confidence": CONFIDENCE_THRESHOLD - 0.1}]


def test_a_confident_result_persists_while_a_low_confidence_one_in_the_same_document_is_held_back(monkeypatch):
    posts = []

    class _FakeResp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"procedure_order_id": 1, "result_ids": [1]}

    def fake_post(url, **kwargs):
        posts.append(kwargs.get("json"))
        return _FakeResp()

    monkeypatch.setattr(ingestion_module.httpx, "post", fake_post)

    extraction = LabPdfExtraction(results=[
        _lab_result(test_name="Hemoglobin A1c", confidence=0.9),
        _lab_result(test_name="Fasting Glucose", confidence=0.2),
    ])

    result = persist_lab_results("tok", "1", 34, extraction, "corr-1")

    assert len(posts) == 1
    assert [r["test_name"] for r in posts[0]["results"]] == ["Hemoglobin A1c"]
    assert result["skipped_low_confidence"] == [{"test_name": "Fasting Glucose", "confidence": 0.2}]


def test_a_low_confidence_medication_is_not_persisted(monkeypatch):
    monkeypatch.setattr(ingestion_module, "get_medications", lambda fhir, patient_uuid: [])
    monkeypatch.setattr(ingestion_module, "get_allergies", lambda fhir, patient_uuid: [])
    monkeypatch.setattr(ingestion_module, "FhirClient", lambda bearer_token: object())

    posts = []
    monkeypatch.setattr(
        ingestion_module, "_post_json_tolerant",
        lambda url, headers, json_body, timeout: (posts.append(json_body) or {"ok": True}),
    )

    extraction = IntakeFormExtraction(current_medications=[
        MedicationEntry(name="Lisinopril 10mg", dose="10mg", frequency="daily",
                         confidence=CONFIDENCE_THRESHOLD - 0.1, citation=_DOC_CITATION),
    ])

    result = persist_intake_facts("tok", "1", "patient-uuid-1", extraction, "corr-1")

    assert posts == []
    assert result["medications"][0]["skipped"] is True
    assert result["medications"][0]["reason"] == "low confidence"


def test_a_low_confidence_allergy_is_not_persisted(monkeypatch):
    monkeypatch.setattr(ingestion_module, "get_medications", lambda fhir, patient_uuid: [])
    monkeypatch.setattr(ingestion_module, "get_allergies", lambda fhir, patient_uuid: [])
    monkeypatch.setattr(ingestion_module, "FhirClient", lambda bearer_token: object())

    posts = []
    monkeypatch.setattr(
        ingestion_module, "_post_json_tolerant",
        lambda url, headers, json_body, timeout: (posts.append(json_body) or {"ok": True}),
    )

    extraction = IntakeFormExtraction(allergies=[
        AllergyEntry(allergen="Penicillin", reaction="Rash",
                     confidence=CONFIDENCE_THRESHOLD - 0.1, citation=_DOC_CITATION),
    ])

    result = persist_intake_facts("tok", "1", "patient-uuid-1", extraction, "corr-1")

    assert posts == []
    assert result["allergies"][0]["skipped"] is True
    assert result["allergies"][0]["reason"] == "low confidence"
