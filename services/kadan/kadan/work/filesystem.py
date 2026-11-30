"""Folder inspection and browsing on the computer running the Work sidecar."""

from __future__ import annotations

import asyncio
import ctypes
import os
import platform
from pathlib import Path

from ..api.config import ServiceError


def windows_drives() -> list[str]:
    listdrives = getattr(os, "listdrives", None)
    if listdrives is not None:
        return listdrives()
    mask = ctypes.windll.kernel32.GetLogicalDrives()
    if not mask:
        raise OSError("Windows could not list drives")
    return [f"{chr(65 + index)}:\\" for index in range(26) if mask & (1 << index)]


def _directory_info(path: Path) -> dict:
    try:
        is_git_repo = (path / ".git").exists()
    except OSError:
        is_git_repo = False
    return {
        "name": path.name or str(path),
        "path": str(path),
        "is_git_repo": is_git_repo,
    }


def _resolve_directory(path_str: str | None) -> Path:
    try:
        path = (
            Path(path_str).expanduser().resolve()
            if path_str and path_str.strip()
            else Path.home().resolve()
        )
        if path.is_dir():
            return path
    except (OSError, RuntimeError, ValueError) as exc:
        raise ServiceError(
            "Kadan could not open that folder.", 403, "folder_unreadable"
        ) from exc
    raise ServiceError(
        "That folder could not be found on this computer.", 404, "folder_not_found"
    )


async def inspect_directory(path_str: str) -> dict:
    try:
        return await asyncio.to_thread(
            lambda: _directory_info(_resolve_directory(path_str))
        )
    except OSError as exc:
        raise ServiceError(
            "Kadan could not open that folder.", 403, "folder_unreadable"
        ) from exc


def _browse_directory(path_str: str | None) -> dict:
    target = _resolve_directory(path_str)
    try:
        home = str(Path.home().resolve())
        volumes = windows_drives() if platform.system() == "Windows" else ["/"]
        roots = [{"name": "Home", "path": home}]
        roots.extend({"name": path, "path": path} for path in volumes if path != home)
        children: list[Path] = []
        for child in target.iterdir():
            if child.name.startswith("."):
                continue
            try:
                if child.is_dir():
                    children.append(child)
            except OSError:
                continue
        children.sort(key=lambda child: child.name.casefold())
        entries = [_directory_info(child) for child in children[:500]]
    except OSError as exc:
        raise ServiceError(
            "Kadan does not have permission to open that folder.",
            403,
            "folder_unreadable",
        ) from exc
    return {
        "current_path": str(target),
        "parent_path": str(target.parent) if target.parent != target else None,
        "entries": entries,
        "roots": roots,
    }


async def browse_directory(path_str: str | None = None) -> dict:
    return await asyncio.to_thread(_browse_directory, path_str)
