import json
import sys
from pathlib import Path

import pytest

from scripts import acceptance_lan

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("192.168.1.10:8000", ("192.168.1.10", 8000)),
        ("[::1]:8000", ("::1", 8000)),
    ],
)
def test_acceptance_parses_socket_address(text, expected):
    assert acceptance_lan.parse_address(text) == expected


def test_acceptance_rejects_web_urls_as_socket_addresses():
    with pytest.raises(ValueError):
        acceptance_lan.parse_address("http://attendance.local:8000")


def test_acceptance_reports_invalid_server_address_without_traceback(monkeypatch, capsys):
    monkeypatch.setattr(
        sys,
        "argv",
        ["acceptance_lan.py", "--server-address", "bad-address"],
    )

    assert acceptance_lan.main() == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert "IP:cổng" in payload["error"]


def test_source_runner_has_server_watchdog_and_explicit_entrypoints():
    script = (ROOT / "scripts" / "run_all.ps1").read_text(encoding="utf-8")
    assert "server_launcher.py" in script
    assert "admin_launcher.py" in script
    assert "client_launcher.py" in script
    assert "Wait-Process -Id" in script
    assert "-WindowStyle Hidden" in script
    assert "/PID $($AdminShell.Id) /T /F" in script
    assert "/PID $($UserShell.Id) /T /F" in script


def test_setup_only_seeds_an_empty_database():
    script = (ROOT / "scripts" / "setup.ps1").read_text(encoding="utf-8")
    assert "seed_sample_data.py' --if-empty --skip-backups" in script
