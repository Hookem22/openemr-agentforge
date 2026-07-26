"""Regression guard for AgentForge vulnerability report 16.

The exploit proved that a user with the broad OpenEMR `patients`/`med` role could supply another
patient's pid to `interface/modules/copilot/proxy.php` and make the agent query that chart before
any per-patient authorization decision. This static guard keeps the narrow PHP auth bridge honest:
the care-team relationship check must remain in the proxy, and it must run before the proxy resolves
the patient's FHIR id or forwards anything to the agent service.
"""

from pathlib import Path


PROXY_PATH = Path(__file__).resolve().parents[2] / "interface/modules/copilot/proxy.php"


def test_proxy_requires_care_team_relationship_before_agent_call() -> None:
    source = PROXY_PATH.read_text(encoding="utf-8")

    care_team_check = source.index("$careTeamRow = sqlQuery(")
    patient_resolution = source.index("$patientRow = sqlQuery(")
    agent_forward = source.index("$agentResp = $httpClient->post(")

    assert care_team_check < patient_resolution
    assert care_team_check < agent_forward
    assert "not authorized: no documented care-team relationship with this patient" in source


def test_proxy_care_team_query_accepts_only_documented_provider_relationships() -> None:
    source = PROXY_PATH.read_text(encoding="utf-8")

    assert "patient_data WHERE pid = ? AND providerID = ?" in source
    assert "form_encounter WHERE pid = ? AND provider_id = ?" in source
    assert "[$pid, $authUserId, $pid, $authUserId]" in source
