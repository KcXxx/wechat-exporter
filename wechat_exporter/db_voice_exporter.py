from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any


NODE_ROOT = Path(__file__).with_name("node")
NODE_SCRIPT = NODE_ROOT / "db_voice_exporter.cjs"
NODE_DEP = NODE_ROOT / "node_modules" / "silk-wasm" / "package.json"


def ensure_node_runtime() -> None:
    if not shutil.which("node"):
        raise RuntimeError("Missing Node.js. Install Node.js 22+ first.")
    if not NODE_SCRIPT.is_file():
        raise RuntimeError(f"Missing helper script: {NODE_SCRIPT}")
    if not NODE_DEP.is_file():
        raise RuntimeError(
            "Missing Node dependency 'silk-wasm'. Install it first with:\n"
            f"npm install --prefix {NODE_ROOT}"
        )


def _run_node(command: str, args: list[str]) -> dict[str, Any]:
    ensure_node_runtime()
    env = os.environ.copy()
    env.setdefault("NODE_NO_WARNINGS", "1")
    result = subprocess.run(
        ["node", str(NODE_SCRIPT), command, *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
    )
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip() or f"Node helper failed with exit code {result.returncode}"
        raise RuntimeError(detail)
    payload = result.stdout.strip()
    if not payload:
        raise RuntimeError("Node helper returned no output.")
    try:
        return json.loads(payload)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Failed to parse helper output: {payload}") from exc


def list_wechat_db_sessions(
    db_root: Path,
    raw_db_key: str,
    contains: str | None = None,
    only_with_voice: bool = False,
) -> dict[str, Any]:
    args = [
        "--db-root",
        str(db_root.expanduser().resolve()),
        "--raw-db-key",
        raw_db_key.strip(),
    ]
    if contains:
        args.extend(["--contains", contains])
    if only_with_voice:
        args.append("--only-with-voice")
    return _run_node("list-sessions", args)


def export_wechat_db_voices(
    db_root: Path,
    raw_db_key: str,
    output_dir: Path,
    sessions: list[str],
    sample_rate: int = 24000,
    keep_decrypted_temp: bool = False,
) -> dict[str, Any]:
    args = [
        "--db-root",
        str(db_root.expanduser().resolve()),
        "--raw-db-key",
        raw_db_key.strip(),
        "--output",
        str(output_dir.expanduser().resolve()),
        "--sample-rate",
        str(sample_rate),
    ]
    for session in sessions:
        args.extend(["--session", session])
    if keep_decrypted_temp:
        args.append("--keep-decrypted-temp")
    return _run_node("export-voices", args)
