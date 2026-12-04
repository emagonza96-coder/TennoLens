"""Comprobación y descarga segura de actualizaciones desde GitHub Releases."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests

from relicscanner import __version__

GITHUB_REPO = "emagonza96-coder/TennoLens"
RELEASES_API_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases?per_page=10"
RELEASES_WEB_URL = f"https://github.com/{GITHUB_REPO}/releases"
USER_AGENT = f"TennoLens/{__version__}"

_SEMVER_RE = re.compile(
    r"^\s*v?(\d+)\.(\d+)(?:\.(\d+))?(?:[-.]?(a|alpha|b|beta|rc)\.?(\d+)?)?",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ReleaseInfo:
    """Metadatos de un Release disponible en GitHub."""

    tag_name: str
    version: str
    title: str
    body: str
    html_url: str
    prerelease: bool
    asset_name: str | None = None
    asset_url: str | None = None
    asset_size: int = 0


def parse_version(raw: str) -> tuple[int, int, int, int, int]:
    """Convierte etiquetas tipo 'v0.3.0-beta' o '0.3.0b0' a tupla comparable."""
    m = _SEMVER_RE.match(raw or "")
    if not m:
        return (0, 0, 0, 0, 0)
    major = int(m.group(1))
    minor = int(m.group(2))
    patch = int(m.group(3) or 0)
    pre_kind = (m.group(4) or "").lower()
    pre_num = int(m.group(5) or 0)
    if not pre_kind:
        stage = 3
    elif pre_kind.startswith("rc"):
        stage = 2
    elif pre_kind.startswith("b"):
        stage = 1
    else:
        stage = 0
    return (major, minor, patch, stage, pre_num)


def _select_setup_asset(assets: list[Any]) -> tuple[str | None, str | None, int]:
    fallback: tuple[str, str, int] | None = None
    for raw in assets or []:
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("name", "")).strip()
        url = str(raw.get("browser_download_url", "")).strip()
        size = int(raw.get("size", 0) or 0)
        if not name or not url or not name.lower().endswith(".exe"):
            continue
        if "setup" in name.lower():
            return name, url, size
        if fallback is None:
            fallback = (name, url, size)
    return fallback if fallback is not None else (None, None, 0)


def pick_latest_release(
    raw_releases: list[dict[str, Any]],
    current_version: str = __version__,
) -> ReleaseInfo | None:
    """Devuelve el Release no-borrador más reciente superior a current_version, o None."""
    cur_tuple = parse_version(current_version)
    best_tuple = cur_tuple
    best_info: ReleaseInfo | None = None

    for raw in raw_releases or []:
        if not isinstance(raw, dict) or raw.get("draft"):
            continue
        tag = str(raw.get("tag_name", "")).strip()
        if not tag:
            continue
        ver_str = tag.lstrip("vV")
        ver_tuple = parse_version(tag)
        if ver_tuple <= best_tuple:
            continue
        asset_name, asset_url, asset_size = _select_setup_asset(raw.get("assets") or [])
        best_tuple = ver_tuple
        best_info = ReleaseInfo(
            tag_name=tag,
            version=ver_str,
            title=str(raw.get("name") or tag).strip(),
            body=str(raw.get("body") or "").strip(),
            html_url=str(raw.get("html_url") or RELEASES_WEB_URL).strip(),
            prerelease=bool(raw.get("prerelease", False)),
            asset_name=asset_name,
            asset_url=asset_url,
            asset_size=asset_size,
        )
    return best_info


def fetch_github_releases(timeout_s: float = 8.0) -> list[dict[str, Any]]:
    resp = requests.get(
        RELEASES_API_URL,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": USER_AGENT,
        },
        timeout=timeout_s,
    )
    resp.raise_for_status()
    data = resp.json()
    if not isinstance(data, list):
        raise ValueError("Respuesta inesperada de GitHub Releases")
    return data


def check_for_updates(
    current_version: str = __version__,
    timeout_s: float = 8.0,
    fetcher: Callable[[], list[dict[str, Any]]] | None = None,
) -> ReleaseInfo | None:
    """Consulta GitHub Releases y devuelve ReleaseInfo si hay una versión más nueva."""
    raw_releases = fetcher() if fetcher is not None else fetch_github_releases(timeout_s=timeout_s)
    return pick_latest_release(raw_releases, current_version=current_version)


def download_installer(
    release: ReleaseInfo,
    dest_dir: Path | None = None,
    on_progress: Callable[[int, int], None] | None = None,
    timeout_s: float = 60.0,
    getter: Any = requests.get,
) -> Path:
    """Descarga el instalador .exe en disco de forma atómica verificando el tamaño esperado."""
    if not release.asset_url:
        raise ValueError("El release no incluye un instalador .exe adjunto")

    target_dir = Path(dest_dir) if dest_dir is not None else Path(tempfile.gettempdir())
    target_dir.mkdir(parents=True, exist_ok=True)
    safe_ver = re.sub(r"[^a-zA-Z0-9._-]+", "_", release.version or "update")
    final_path = target_dir / f"TennoLens-Setup-{safe_ver}.exe"
    part_path = target_dir / f".TennoLens-Setup-{safe_ver}.exe.part"

    downloaded = 0
    try:
        with getter(
            release.asset_url,
            headers={"User-Agent": USER_AGENT},
            stream=True,
            timeout=timeout_s,
        ) as resp:
            resp.raise_for_status()
            total = int(resp.headers.get("Content-Length") or release.asset_size or 0)
            with part_path.open("wb") as fh:
                for chunk in resp.iter_content(chunk_size=65536):
                    if not chunk:
                        continue
                    fh.write(chunk)
                    downloaded += len(chunk)
                    if on_progress is not None:
                        on_progress(downloaded, total)

        if release.asset_size > 0 and downloaded != release.asset_size:
            raise RuntimeError(
                f"Descarga incompleta ({downloaded} de {release.asset_size} bytes)"
            )
        if downloaded == 0:
            raise RuntimeError("El instalador descargado está vacío")
        os.replace(part_path, final_path)
        return final_path
    except Exception:
        try:
            if part_path.exists():
                part_path.unlink()
        except OSError:
            pass
        raise


def build_installer_command(installer_path: Path) -> list[str]:
    """Construye los argumentos de Inno Setup para actualizar y relanzar la app sin fricción."""
    return [
        str(installer_path),
        "/SILENT",
        "/CLOSEAPPLICATIONS",
        "/FORCECLOSEAPPLICATIONS",
        "/RESTARTAPPLICATIONS",
    ]


def launch_installer(installer_path: Path) -> None:
    """Lanza el instalador desacoplado del proceso actual para permitir reemplazo limpio."""
    cmd = build_installer_command(installer_path)
    kwargs: dict[str, Any] = {"close_fds": True}
    if sys.platform == "win32":
        kwargs["creationflags"] = (
            getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        )
    subprocess.Popen(cmd, **kwargs)
