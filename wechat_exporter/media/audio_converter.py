from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from wechat_exporter.media.voice_detector import DIRECT_PLAYABLE_EXTENSIONS
from wechat_exporter.utils import ensure_dir


def unique_output_path(path: Path) -> Path:
    if not path.exists():
        return path
    stem = path.stem
    suffix = path.suffix
    for index in range(2, 10_000):
        candidate = path.with_name(f"{stem}_{index}{suffix}")
        if not candidate.exists():
            return candidate
    raise RuntimeError(f"Unable to create unique output path for {path}")


def copy_or_convert_audio(source: Path, output_dir: Path, output_stem: str) -> dict[str, str]:
    ensure_dir(output_dir)
    source_ext = source.suffix.lower()
    if source_ext in DIRECT_PLAYABLE_EXTENSIONS:
        target = unique_output_path(output_dir / f"{output_stem}{source_ext}")
        shutil.copy2(source, target)
        return {
            "exported_path": str(target),
            "original_format": source_ext.lstrip("."),
            "exported_format": source_ext.lstrip("."),
            "conversion_status": "copied",
            "error_message": "",
        }

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return {
            "exported_path": "",
            "original_format": source_ext.lstrip(".") or "unknown",
            "exported_format": "",
            "conversion_status": "failed_missing_ffmpeg",
            "error_message": "ffmpeg not found. Install it with Homebrew: brew install ffmpeg",
        }

    target = unique_output_path(output_dir / f"{output_stem}.mp3")
    cmd = [ffmpeg, "-y", "-i", str(source), str(target)]
    completed = subprocess.run(cmd, capture_output=True, text=True, timeout=120, check=False)
    if completed.returncode != 0 or not target.exists():
        return {
            "exported_path": "",
            "original_format": source_ext.lstrip(".") or "unknown",
            "exported_format": "mp3",
            "conversion_status": "failed_conversion",
            "error_message": (completed.stderr or completed.stdout or "ffmpeg conversion failed").strip(),
        }
    return {
        "exported_path": str(target),
        "original_format": source_ext.lstrip(".") or "unknown",
        "exported_format": "mp3",
        "conversion_status": "converted",
        "error_message": "",
    }
