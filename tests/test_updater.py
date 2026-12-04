"""Pruebas unitarias para comprobación y descarga de actualizaciones desde GitHub Releases."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from relicscanner.core.updater import (
    ReleaseInfo,
    build_installer_command,
    check_for_updates,
    download_installer,
    parse_version,
    pick_latest_release,
)


def test_parse_version_and_ordering() -> None:
    assert parse_version("v0.2.0-beta") < parse_version("v0.3.0-beta")
    assert parse_version("0.3.0b0") < parse_version("0.3.0")
    assert parse_version("v0.3.0") < parse_version("0.10.0-beta")
    assert parse_version("v0.3.0-beta") == parse_version("0.3.0b0")


def test_pick_latest_release_handles_prereleases_and_skips_drafts() -> None:
    sample_releases = [
        {
            "tag_name": "v9.9.9",
            "draft": True,
            "prerelease": False,
            "assets": [{"name": "RelicScanner-Setup-Beta.exe", "browser_download_url": "https://x/draft.exe", "size": 100}],
        },
        {
            "tag_name": "v0.2.0-beta",
            "name": "Beta 0.2",
            "body": "Old",
            "html_url": "https://github.com/example/releases/v0.2.0-beta",
            "draft": False,
            "prerelease": True,
            "assets": [{"name": "RelicScanner-Setup-Beta.exe", "browser_download_url": "https://x/0.2.exe", "size": 100}],
        },
        {
            "tag_name": "v0.4.0-beta",
            "name": "Beta 0.4",
            "body": "Nuevo",
            "html_url": "https://github.com/example/releases/v0.4.0-beta",
            "draft": False,
            "prerelease": True,
            "assets": [
                {"name": "notes.txt", "browser_download_url": "https://x/notes.txt", "size": 12},
                {"name": "TennoLens-Setup-Beta.exe", "browser_download_url": "https://x/0.4.exe", "size": 4096},
            ],
        },
    ]

    found = check_for_updates(current_version="0.3.0-beta", fetcher=lambda: sample_releases)
    assert found is not None
    assert found.tag_name == "v0.4.0-beta"
    assert found.asset_name == "TennoLens-Setup-Beta.exe"
    assert found.asset_size == 4096
    assert found.prerelease is True

    assert pick_latest_release(sample_releases, current_version="0.4.0-beta") is None


def test_download_installer_verifies_size_and_builds_silent_cmd(tmp_path: Path) -> None:
    payload = b"MZ-fake-setup-binary-payload-12345"

    class _FakeResponse:
        def __init__(self, data: bytes, content_len: int) -> None:
            self._data = data
            self.headers = {"Content-Length": str(content_len)}

        def __enter__(self) -> "_FakeResponse":
            return self

        def __exit__(self, *_args: Any) -> None:
            return None

        def raise_for_status(self) -> None:
            return None

        def iter_content(self, chunk_size: int = 65536):
            yield self._data[:10]
            yield self._data[10:]

    rel = ReleaseInfo(
        tag_name="v0.4.0-beta",
        version="0.4.0-beta",
        title="Beta 0.4",
        body="Notas",
        html_url="https://github.com/example",
        prerelease=True,
        asset_name="RelicScanner-Setup-Beta.exe",
        asset_url="https://example.test/RelicScanner-Setup-Beta.exe",
        asset_size=len(payload),
    )

    progress_events: list[tuple[int, int]] = []
    dest = download_installer(
        rel,
        dest_dir=tmp_path,
        on_progress=lambda done, tot: progress_events.append((done, tot)),
        getter=lambda *_a, **_kw: _FakeResponse(payload, len(payload)),
    )
    assert dest.is_file()
    assert dest.read_bytes() == payload
    assert progress_events[-1] == (len(payload), len(payload))
    assert build_installer_command(dest) == [
        str(dest),
        "/SILENT",
        "/CLOSEAPPLICATIONS",
        "/FORCECLOSEAPPLICATIONS",
        "/RESTARTAPPLICATIONS",
    ]

    # Descarga incompleta debe fallar y limpiar archivo .part
    bad_rel = ReleaseInfo(**{**rel.__dict__, "asset_size": len(payload) + 99})
    with pytest.raises(RuntimeError, match="incompleta"):
        download_installer(
            bad_rel,
            dest_dir=tmp_path,
            getter=lambda *_a, **_kw: _FakeResponse(payload, len(payload)),
        )
    assert not list(tmp_path.glob("*.part"))
