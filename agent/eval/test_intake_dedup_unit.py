"""Regression test for Final feedback (FHIR/OpenEMR round-trip robustness, "idempotent under
re-ingestion"): unlike persist_lab_results (server-side external_id dedup), the /medication and
/allergy endpoints persist_intake_facts posts to have no dedup of their own -- re-ingesting the same
intake form previously created a duplicate MedicationRequest/AllergyIntolerance every time. Fixed by
checking the patient's current medications/allergies (via the same FHIR tools.py functions the chat
agent already uses) before each POST and skipping anything that already matches by name.

No live FHIR, no network -- get_medications/get_allergies and the actual POST helper are both
monkeypatched.
"""
from __future__ import annotations

from app import ingestion as ingestion_module
from app.ingestion import persist_intake_facts
from app.schemas import AllergyEntry, Citation, IntakeFormExtraction, MedicationEntry

_DOC_CITATION = Citation(source_type="document", source_id="doc-1")


def _extraction(**overrides) -> IntakeFormExtraction:
    base = {"current_medications": [], "allergies": []}
    base.update(overrides)
    return IntakeFormExtraction(**base)


def test_a_medication_already_on_the_chart_is_skipped_not_reposted(monkeypatch):
    monkeypatch.setattr(
        ingestion_module, "get_medications",
        lambda fhir, patient_uuid: [{"drug": "Metformin 500mg", "resource_type": "MedicationRequest"}],
    )
    monkeypatch.setattr(ingestion_module, "get_allergies", lambda fhir, patient_uuid: [])
    monkeypatch.setattr(ingestion_module, "FhirClient", lambda bearer_token: object())

    posts = []
    monkeypatch.setattr(
        ingestion_module, "_post_json_tolerant",
        lambda url, headers, json_body, timeout: (posts.append(json_body) or {"ok": True}),
    )

    extraction = _extraction(
        current_medications=[
            MedicationEntry(name="Metformin 500mg", dose="500mg", frequency="daily", confidence=0.9, citation=_DOC_CITATION),
        ]
    )

    result = persist_intake_facts("tok", "1", "patient-uuid-1", extraction, "corr-1")

    assert posts == []  # never re-posted
    assert result["medications"] == [{"ok": True, "skipped": True, "reason": "already documented"}]


def test_a_medication_not_already_on_the_chart_is_posted(monkeypatch):
    monkeypatch.setattr(ingestion_module, "get_medications", lambda fhir, patient_uuid: [])
    monkeypatch.setattr(ingestion_module, "get_allergies", lambda fhir, patient_uuid: [])
    monkeypatch.setattr(ingestion_module, "FhirClient", lambda bearer_token: object())

    posts = []
    monkeypatch.setattr(
        ingestion_module, "_post_json_tolerant",
        lambda url, headers, json_body, timeout: (posts.append(json_body) or {"ok": True}),
    )

    extraction = _extraction(
        current_medications=[
            MedicationEntry(name="Lisinopril 10mg", dose="10mg", frequency="daily", confidence=0.9, citation=_DOC_CITATION),
        ]
    )

    result = persist_intake_facts("tok", "1", "patient-uuid-1", extraction, "corr-1")

    assert len(posts) == 1
    assert posts[0]["title"] == "Lisinopril 10mg"
    assert result["medications"] == [{"ok": True}]


def test_matching_is_case_insensitive_and_whitespace_tolerant(monkeypatch):
    monkeypatch.setattr(
        ingestion_module, "get_medications",
        lambda fhir, patient_uuid: [{"drug": "  metformin 500mg  ", "resource_type": "MedicationRequest"}],
    )
    monkeypatch.setattr(ingestion_module, "get_allergies", lambda fhir, patient_uuid: [])
    monkeypatch.setattr(ingestion_module, "FhirClient", lambda bearer_token: object())

    posts = []
    monkeypatch.setattr(
        ingestion_module, "_post_json_tolerant",
        lambda url, headers, json_body, timeout: (posts.append(json_body) or {"ok": True}),
    )

    extraction = _extraction(
        current_medications=[
            MedicationEntry(name="METFORMIN 500MG", dose="500mg", frequency="daily", confidence=0.9, citation=_DOC_CITATION),
        ]
    )

    persist_intake_facts("tok", "1", "patient-uuid-1", extraction, "corr-1")

    assert posts == []


def test_an_allergy_already_on_the_chart_is_skipped_not_reposted(monkeypatch):
    monkeypatch.setattr(ingestion_module, "get_medications", lambda fhir, patient_uuid: [])
    monkeypatch.setattr(
        ingestion_module, "get_allergies",
        lambda fhir, patient_uuid: [{"allergen": "Penicillin", "resource_type": "AllergyIntolerance"}],
    )
    monkeypatch.setattr(ingestion_module, "FhirClient", lambda bearer_token: object())

    posts = []
    monkeypatch.setattr(
        ingestion_module, "_post_json_tolerant",
        lambda url, headers, json_body, timeout: (posts.append(json_body) or {"ok": True}),
    )

    extraction = _extraction(
        allergies=[
            AllergyEntry(allergen="Penicillin", reaction="Rash", confidence=0.9, citation=_DOC_CITATION),
        ]
    )

    result = persist_intake_facts("tok", "1", "patient-uuid-1", extraction, "corr-1")

    assert posts == []
    assert result["allergies"] == [{"ok": True, "skipped": True, "reason": "already documented"}]
