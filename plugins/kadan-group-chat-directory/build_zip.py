#!/usr/bin/env python3
"""Build a deterministic OpenAI Plugin Directory submission ZIP from this folder.

Writes ``../kadan-group-chat-directory.zip`` (outside this plugin directory,
ignored by git so binary archives are not committed to the repository).
"""

from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent
OUTPUT_ZIP = PLUGIN_ROOT.parent / "kadan-group-chat-directory.zip"
INCLUDE_FILES = (
    "plugin.json",
    "mcp.json",
    "skills/kadan-group-chat/SKILL.md",
    "assets/logo.png",
    "assets/composer-icon.png",
)


def build_submission_zip(output_path: Path = OUTPUT_ZIP) -> Path:
    manifest = json.loads((PLUGIN_ROOT / "plugin.json").read_text(encoding="utf-8"))
    mcp = json.loads((PLUGIN_ROOT / "mcp.json").read_text(encoding="utf-8"))
    assert (
        manifest.get("$schema")
        == "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
    ), "plugin.json missing Agent Plugins 1.0 schema"
    assert (
        mcp.get("$schema") == "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json"
    ), "mcp.json missing Agent Plugins 1.0 schema"
    assert not (PLUGIN_ROOT / ".app.json").exists(), (
        "Public directory submission ZIP must not include .app.json"
    )

    fixed_date = (2026, 1, 1, 0, 0, 0)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for rel_path in INCLUDE_FILES:
            source = PLUGIN_ROOT / rel_path
            if not source.is_file():
                raise FileNotFoundError(f"Missing required plugin asset: {source}")
            info = zipfile.ZipInfo(rel_path, date_time=fixed_date)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, source.read_bytes())
    return output_path


if __name__ == "__main__":
    dest = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else OUTPUT_ZIP
    written = build_submission_zip(dest)
    print(f"Wrote {written} ({written.stat().st_size} bytes)")
