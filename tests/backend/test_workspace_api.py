import json
from datetime import UTC, datetime, timedelta

import pytest
from test_scan_api import _make_payload, _persist_completed_report

from mxready.models import MigrationChecklistItem, ScanStatus


def test_history_filters_and_pages_without_report_payloads(client, report_factory):
    report = _persist_completed_report(client, report_factory)
    client.post("/api/scans", json={"repo_url": "https://gitee.com/example/other"})
    response = client.get("/api/scans", params={"status": "completed", "q": "project", "limit": 1})
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 1
    assert data["items"][0]["id"] == str(report.scan_id)
    assert "report_json" not in data["items"][0]
    assert client.get("/api/scans", params={"q": "%' OR 1=1 --"}).json()["total"] == 0
    assert client.get("/api/scans", params={"limit": 1000}).status_code == 400


def test_verification_history_keeps_runs_and_redacts_detail(client, report_factory):
    report = _persist_completed_report(client, report_factory)
    for days in (31, 0):
        payload = json.loads(
            _make_payload(
                scan_id=report.scan_id,
                repository_commit=report.repository.commit,
                finished_at=datetime.now(UTC) - timedelta(days=days),
            )
        )
        payload["checks"][0]["stdout"] = "TOKEN=private-test-value <script>alert(1)</script>"
        result = client.post(f"/api/scans/{report.scan_id}/verification-runs", json=payload)
        assert result.status_code == 200
    page = client.get(f"/api/scans/{report.scan_id}/verification-runs").json()
    assert page["total"] == 2
    assert [row["status"] for row in page["items"]] == ["verified", "stale"]
    assert page["items"][0]["is_latest"] is True
    assert page["items"][1]["is_latest"] is False
    detail = client.get(f"/api/scans/{report.scan_id}/verification-runs/{page['items'][0]['id']}")
    assert detail.status_code == 200
    assert "private-test-value" not in detail.text
    assert "[REDACTED]" in detail.text
    assert "expires_at" in detail.json()["summary"]
    assert detail.json()["build_evidence"] is None


@pytest.mark.parametrize(
    ("scenario", "expected"),
    [
        ("complete", "match"),
        ("different-install", "mismatch"),
        ("shadowed-module", "mismatch"),
        ("different-patch", "mismatch"),
        ("different-wheel", "mismatch"),
        ("different-member", "mismatch"),
        ("missing-local-wheel", "unavailable"),
        ("missing-module-digest", "unavailable"),
        ("missing-metadata", "unavailable"),
        ("missing-probe", "unavailable"),
        ("wrong-commit", None),
        ("wrong-command", None),
        ("injected-status", None),
        ("failed-command", None),
    ],
)
def test_verification_build_evidence_round_trips_through_history(
    client, report_factory, scenario, expected
):
    report = _persist_completed_report(client, report_factory)
    commit = report.repository.commit
    payload = json.loads(
        _make_payload(
            scan_id=report.scan_id,
            repository_commit=commit,
            finished_at=datetime.now(UTC),
        )
    )
    payload["repository_state"] = {
        "commit": commit,
        "dirty": False,
        "working_directory": "/private/checkout",
    }
    payload["commands"] = [
        {
            "id": "smoke",
            "command": ["python", "smoke.py"],
            "status": "passed",
            "timeout_seconds": 60,
            "return_code": 0,
            "duration_ms": 1,
        }
    ]
    probe = {
        "origin": "distribution-file",
        "module_file_sha256": "d" * 64,
        "installed_wheel_sha256": "c" * 64,
    }
    evidence = {
        "schema_version": "1.0",
        "upstream_commit": commit,
        "command_id": "smoke",
        "module": "widget",
        "distribution": "widget-example",
        "wheel_member": "widget/__init__.py",
        "patch_sha256": "b" * 64,
        "wheel_sha256": "c" * 64,
        "observed_patch_sha256": "b" * 64,
        "observed_wheel_sha256": "c" * 64,
        "wheel_member_sha256": "d" * 64,
        "probe": probe,
    }
    if scenario == "different-install":
        probe["installed_wheel_sha256"] = "e" * 64
    elif scenario == "shadowed-module":
        probe["origin"] = "different-file"
    elif scenario == "different-patch":
        evidence["observed_patch_sha256"] = "e" * 64
    elif scenario == "different-wheel":
        evidence["observed_wheel_sha256"] = "e" * 64
    elif scenario == "different-member":
        probe["module_file_sha256"] = "e" * 64
    elif scenario == "missing-local-wheel":
        evidence["observed_wheel_sha256"] = None
    elif scenario == "missing-module-digest":
        probe["module_file_sha256"] = None
    elif scenario == "missing-metadata":
        probe["installed_wheel_sha256"] = None
    elif scenario == "missing-probe":
        evidence["probe"] = None
    elif scenario == "wrong-commit":
        evidence["upstream_commit"] = "e" * 40
    elif scenario == "wrong-command":
        evidence["command_id"] = "other"
    elif scenario == "injected-status":
        evidence["status"] = "match"
    elif scenario == "failed-command":
        payload["commands"][0].update(status="failed", return_code=1)
        payload["overall_status"] = "failed"
    payload["build_evidence"] = evidence

    url = f"/api/scans/{report.scan_id}/verification-runs"
    response = client.post(url, json=payload)
    if expected is None:
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "VERIFICATION_SCHEMA_INVALID"
        return
    assert response.status_code == 200, response.text
    assert response.json()["static_status"] == report.static_status
    assert response.json()["verification_status"] == "verified"
    record = client.get(url).json()["items"][0]
    detail = client.get(f"{url}/{record['id']}")
    assert detail.status_code == 200
    assert detail.json()["build_evidence"] == {"status": expected, "evidence": evidence}
    assert "/private/checkout" not in detail.text


def test_checklist_is_persistent_independent_of_verification(client, report_factory):
    report = _persist_completed_report(client, report_factory)
    report = report.model_copy(
        update={
            "migration_checklist": [
                MigrationChecklistItem(
                    rule_id="MXR-TEST-001",
                    title="Review",
                    action="Review manually",
                    affected_files=["a.cu"],
                )
            ]
        }
    )
    store = client.app.state.store
    store.save_report(report)
    response = client.patch(
        f"/api/scans/{report.scan_id}/checklist/MXR-TEST-001", json={"completed": True}
    )
    assert response.status_code == 200
    assert response.json()["migration_checklist"][0]["completed"] is True
    payload = _make_payload(
        scan_id=report.scan_id,
        repository_commit=report.repository.commit,
        finished_at=datetime.now(UTC),
    )
    client.post(
        f"/api/scans/{report.scan_id}/verification-runs",
        content=payload,
        headers={"Content-Type": "application/json"},
    )
    refreshed = client.get(f"/api/scans/{report.scan_id}/report").json()
    assert refreshed["migration_checklist"][0]["completed"] is True
    assert refreshed["static_status"] == report.static_status
    assert (
        client.patch(
            f"/api/scans/{report.scan_id}/checklist/MISSING", json={"completed": True}
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/scans/{report.scan_id}/checklist/MXR-TEST-001", json={"completed": "true"}
        ).status_code
        == 400
    )


def test_history_order_is_stable_and_offset_supported(client, report_factory):
    first = _persist_completed_report(client, report_factory)
    second = _persist_completed_report(client, report_factory)
    page = client.get("/api/scans", params={"limit": 1}).json()
    next_page = client.get("/api/scans", params={"limit": 1, "offset": 1}).json()
    assert page["items"][0]["id"] == str(second.scan_id)
    assert next_page["items"][0]["id"] == str(first.scan_id)
    client.app.state.store.update_job(
        first.scan_id, status=ScanStatus.FAILED, stage_message="failed"
    )
    assert client.get("/api/scans", params={"status": "failed"}).json()["total"] == 1


def test_verification_detail_is_bound_to_scan(client, report_factory):
    from uuid import uuid4

    report = _persist_completed_report(client, report_factory)
    other = _persist_completed_report(client, report_factory)
    payload = _make_payload(
        scan_id=report.scan_id,
        repository_commit=report.repository.commit,
        finished_at=datetime.now(UTC),
    )
    client.post(
        f"/api/scans/{report.scan_id}/verification-runs",
        content=payload,
        headers={"Content-Type": "application/json"},
    )
    run_id = client.get(f"/api/scans/{report.scan_id}/verification-runs").json()["items"][0]["id"]
    assert client.get(f"/api/scans/{other.scan_id}/verification-runs/{run_id}").status_code == 404
    assert client.get(f"/api/scans/{uuid4()}/verification-runs").status_code == 404


def test_upgrade_preserves_last_legacy_verification_once(tmp_path, report_factory):
    import sqlite3
    from contextlib import closing

    from mxready.models import VerificationRun
    from mxready.persistence.sqlite import _MIGRATIONS, SQLiteStore

    path = tmp_path / "old.db"
    with closing(sqlite3.connect(path)) as connection, connection:
        for migration in _MIGRATIONS[:5]:
            connection.execute(migration)
        connection.execute("PRAGMA user_version = 5")
    store = SQLiteStore(path)
    job = store.create_job("https://github.com/example/project", None)
    report = report_factory(scan_id=job.id)
    run = VerificationRun.model_validate_json(
        _make_payload(
            scan_id=job.id,
            repository_commit=report.repository.commit,
            finished_at=datetime.now(UTC),
        )
    )
    store.save_report(report)
    store.save_verification(job.id, run)
    store.initialize()
    store.initialize()
    rows, total, latest = store.verification_history(job.id)
    assert total == 1 and rows[0][2] == run and latest == rows[0][0]
    # Legacy rows never recorded an upload timestamp separately from job updates.
    assert rows[0][1] is None
