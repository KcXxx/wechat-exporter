from __future__ import annotations

import csv
import hashlib
import json
import shutil
import subprocess
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from wechat_exporter.media.audio_converter import copy_or_convert_audio, unique_output_path
from wechat_exporter.media.voice_detector import (
    IMAGE_EXTENSIONS,
    OTHER_FILE_EXTENSIONS,
    VIDEO_EXTENSIONS,
    VOICE_EXTENSIONS,
)
from wechat_exporter.utils import ensure_dir, path_display, read_text_with_fallback, sanitize_filename

TEXT_EXTENSIONS = {".txt", ".csv", ".json", ".html", ".htm", ".md"}
TEXT_EXPORT_DIRNAME = "text_records"
AUDIO_EXPORT_DIRNAME = "voice_audio_exports"
RAW_AUDIO_EXTENSIONS = VOICE_EXTENSIONS - {".dat"}


@dataclass
class RawExportResult:
    scanned_files: int = 0
    audio_rows: list[dict[str, str]] | None = None
    text_rows: list[dict[str, str]] | None = None

    def __post_init__(self) -> None:
        if self.audio_rows is None:
            self.audio_rows = []
        if self.text_rows is None:
            self.text_rows = []


def format_mtime(path: Path) -> str:
    return datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")


def sha1_short(value: str) -> str:
    return hashlib.sha1(value.encode("utf-8", "replace")).hexdigest()[:10]


def matches_modified_on(path: Path, target_date: date | None) -> bool:
    if target_date is None:
        return True
    return datetime.fromtimestamp(path.stat().st_mtime).date() == target_date


def lowered_parts(path: Path) -> set[str]:
    return {part.lower() for part in path.parts}


def build_output_stem(path: Path, input_dir: Path) -> str:
    relative = path_display(path, input_dir)
    timestamp = datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y%m%d_%H%M%S")
    filename = sanitize_filename(path.stem or path.name or "record", "record")
    return f"{timestamp}__{filename}__{sha1_short(relative)}"


def is_printable_text(text: str) -> bool:
    if not text:
        return False
    printable = sum(1 for char in text if char.isprintable() or char in "\r\n\t")
    return printable / max(len(text), 1) >= 0.85


def guess_text_extension(text: str, source_suffix: str) -> str:
    suffix = source_suffix.lower()
    if suffix in TEXT_EXTENSIONS:
        return suffix
    lowered = text.lstrip().lower()
    if lowered.startswith("<!doctype") or lowered.startswith("<html") or "<div" in lowered or "<br" in lowered:
        return ".html"
    return ".txt"


def read_text_candidate(path: Path) -> tuple[str, str] | None:
    suffix = path.suffix.lower()
    parts = lowered_parts(path)

    if suffix in TEXT_EXTENSIONS:
        return read_text_with_fallback(path), guess_text_extension("", suffix)

    if "img" in parts:
        return None
    if "dat" not in parts:
        return None
    if path.stat().st_size == 0 or path.stat().st_size > 5_000_000:
        return None

    head = path.read_bytes()[:4096]
    if not head or b"\x00" in head:
        return None

    try:
        text = read_text_with_fallback(path)
    except Exception:
        return None

    sample = text[:4096]
    if not is_printable_text(sample):
        return None
    return text, guess_text_extension(text, suffix)


def looks_like_audio_candidate(path: Path) -> bool:
    suffix = path.suffix.lower()
    if suffix in RAW_AUDIO_EXTENSIONS:
        return True
    if suffix in TEXT_EXTENSIONS or suffix in IMAGE_EXTENSIONS or suffix in VIDEO_EXTENSIONS or suffix in OTHER_FILE_EXTENSIONS:
        return False

    parts = lowered_parts(path)
    if "img" in parts or "video" in parts or "v" in parts:
        return False
    if path.stat().st_size < 512:
        return False
    return any(hint in parts for hint in {"voice", "voices", "audio", "audios", "rec", "record"})


def probe_media(path: Path) -> dict[str, str]:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return {"status": "missing_ffprobe"}

    cmd = [
        ffprobe,
        "-v",
        "error",
        "-show_entries",
        "format=format_name,duration:stream=codec_type,codec_name",
        "-of",
        "json",
        str(path),
    ]
    completed = subprocess.run(cmd, capture_output=True, text=True, timeout=30, check=False)
    if completed.returncode != 0:
        return {"status": "probe_failed", "error": (completed.stderr or completed.stdout).strip()}

    try:
        payload = json.loads(completed.stdout or "{}")
    except json.JSONDecodeError:
        return {"status": "probe_failed", "error": "ffprobe returned invalid json"}

    streams = payload.get("streams", [])
    has_audio = any(stream.get("codec_type") == "audio" for stream in streams)
    has_video = any(stream.get("codec_type") == "video" for stream in streams)
    return {
        "status": "ok",
        "has_audio": "yes" if has_audio else "no",
        "has_video": "yes" if has_video else "no",
        "format_name": str(payload.get("format", {}).get("format_name", "")),
    }


def export_text_file(path: Path, input_dir: Path, text_dir: Path) -> dict[str, str] | None:
    candidate = read_text_candidate(path)
    if not candidate:
        return None

    text, export_suffix = candidate
    target = unique_output_path(text_dir / f"{build_output_stem(path, input_dir)}{export_suffix}")
    target.write_text(text, encoding="utf-8")
    return {
        "source_path": str(path),
        "exported_path": str(target),
        "modified_time": format_mtime(path),
        "size_bytes": str(path.stat().st_size),
        "detected_type": export_suffix.lstrip(".") or "text",
    }


def export_audio_file(path: Path, input_dir: Path, audio_dir: Path) -> dict[str, str] | None:
    suffix = path.suffix.lower()
    note = "direct_extension" if suffix in RAW_AUDIO_EXTENSIONS else "ffprobe_audio_only"
    probe = None

    if suffix not in RAW_AUDIO_EXTENSIONS:
        if not looks_like_audio_candidate(path):
            return None
        probe = probe_media(path)
        if probe.get("status") != "ok":
            return None
        if probe.get("has_audio") != "yes" or probe.get("has_video") == "yes":
            return None

    result = copy_or_convert_audio(path, audio_dir, build_output_stem(path, input_dir))
    original_format = result["original_format"]
    if original_format == "unknown" and probe and probe.get("format_name"):
        original_format = probe["format_name"]
    return {
        "source_path": str(path),
        "exported_path": result["exported_path"],
        "modified_time": format_mtime(path),
        "size_bytes": str(path.stat().st_size),
        "original_format": original_format,
        "exported_format": result["exported_format"],
        "conversion_status": result["conversion_status"],
        "note": result["error_message"] or note,
    }


def write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    ensure_dir(path.parent)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def write_summary(path: Path, input_dir: Path, filter_date: date | None, result: RawExportResult) -> None:
    failed_audio = sum(1 for row in result.audio_rows if row["conversion_status"].startswith("failed"))
    lines = [
        "# Raw WeChat Export Summary",
        "",
        f"- Input: {input_dir}",
        f"- Filter date: {filter_date.isoformat() if filter_date else 'all files'}",
        f"- Scanned files: {result.scanned_files}",
        f"- Exported audio files: {len(result.audio_rows)}",
        f"- Exported text files: {len(result.text_rows)}",
        f"- Failed audio conversions: {failed_audio}",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def export_raw_records(input_dir: Path, output_dir: Path, filter_date: date | None = None) -> RawExportResult:
    root = input_dir.expanduser().resolve()
    destination = ensure_dir(output_dir.expanduser().resolve())
    audio_dir = ensure_dir(destination / AUDIO_EXPORT_DIRNAME)
    text_dir = ensure_dir(destination / TEXT_EXPORT_DIRNAME)
    result = RawExportResult()

    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if path.name == ".DS_Store":
            continue
        if not matches_modified_on(path, filter_date):
            continue
        result.scanned_files += 1

        text_row = export_text_file(path, root, text_dir)
        if text_row:
            result.text_rows.append(text_row)
            continue

        audio_row = export_audio_file(path, root, audio_dir)
        if audio_row:
            result.audio_rows.append(audio_row)

    write_csv(
        destination / "voice_audio_manifest.csv",
        [
            "source_path",
            "exported_path",
            "modified_time",
            "size_bytes",
            "original_format",
            "exported_format",
            "conversion_status",
            "note",
        ],
        result.audio_rows,
    )
    write_csv(
        destination / "text_record_manifest.csv",
        ["source_path", "exported_path", "modified_time", "size_bytes", "detected_type"],
        result.text_rows,
    )
    write_summary(destination / "summary.md", root, filter_date, result)
    return result
