from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from wechat_exporter.utils import ensure_dir


@dataclass
class VoiceExportResult:
    scanned_files: int = 0
    exported_files: int = 0
    failed_files: int = 0


def format_mtime(path: Path) -> str:
    return datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")


def write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    ensure_dir(path.parent)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def write_summary(path: Path, input_dir: Path, result: VoiceExportResult) -> None:
    lines = [
        "# WeChat Voice Export Summary",
        "",
        f"- Input: {input_dir}",
        f"- Scanned silk files: {result.scanned_files}",
        f"- Exported wav files: {result.exported_files}",
        f"- Failed files: {result.failed_files}",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def resolve_voice_root(input_dir: Path) -> Path:
    root = input_dir.expanduser().resolve()
    if (root / "MessageTemp").is_dir():
        return root / "MessageTemp"
    return root


def iter_silk_files(voice_root: Path) -> list[Path]:
    return sorted(path for path in voice_root.rglob("*.aud.silk") if path.is_file())


def export_wechat_voice_cache(input_dir: Path, output_dir: Path) -> VoiceExportResult:
    try:
        from pilk import get_duration, silk_to_wav
    except ImportError as exc:  # pragma: no cover - environment-specific dependency.
        raise RuntimeError(
            "Missing dependency 'pilk'. Install it first, for example: python3 -m pip install pilk"
        ) from exc

    voice_root = resolve_voice_root(input_dir)
    destination = ensure_dir(output_dir.expanduser().resolve())
    voices_dir = ensure_dir(destination / "voices")
    rows: list[dict[str, str]] = []
    result = VoiceExportResult()

    for source in iter_silk_files(voice_root):
        result.scanned_files += 1
        relative = source.relative_to(voice_root)
        conversation_group = relative.parts[0] if len(relative.parts) >= 3 else ""
        target_dir = ensure_dir(voices_dir / conversation_group) if conversation_group else voices_dir
        target = target_dir / f"{source.name.removesuffix('.aud.silk')}.wav"
        row = {
            "source_path": str(source),
            "exported_path": str(target),
            "conversation_group": conversation_group,
            "modified_time": format_mtime(source),
            "size_bytes": str(source.stat().st_size),
            "duration_ms": "",
            "conversion_status": "",
            "error_message": "",
        }
        try:
            duration_ms = get_duration(str(source))
            silk_to_wav(str(source), str(target))
            row["duration_ms"] = str(duration_ms)
            row["conversion_status"] = "converted"
            result.exported_files += 1
        except Exception as exc:  # pragma: no cover - depends on real file corpus.
            row["conversion_status"] = "failed"
            row["error_message"] = str(exc)
            result.failed_files += 1
        rows.append(row)

    write_csv(
        destination / "voice_manifest.csv",
        [
            "source_path",
            "exported_path",
            "conversation_group",
            "modified_time",
            "size_bytes",
            "duration_ms",
            "conversion_status",
            "error_message",
        ],
        rows,
    )
    write_summary(destination / "summary.md", input_dir.expanduser().resolve(), result)
    return result
