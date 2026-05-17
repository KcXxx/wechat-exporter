from __future__ import annotations

from collections import Counter
from pathlib import Path

from wechat_exporter.media.voice_detector import (
    IMAGE_EXTENSIONS,
    OTHER_FILE_EXTENSIONS,
    VIDEO_EXTENSIONS,
    VOICE_EXTENSIONS,
)
from wechat_exporter.models import ScanResult

CHAT_EXTENSIONS = {".txt", ".csv", ".json", ".html", ".htm"}
MEDIA_DIR_NAMES = {
    "voice",
    "voices",
    "audio",
    "audios",
    "media",
    "files",
    "file",
    "resource",
    "resources",
    "image",
    "images",
    "video",
    "videos",
    "attachment",
    "attachments",
}


def scan_input(input_dir: Path) -> ScanResult:
    root = input_dir.expanduser().resolve()
    if not root.exists():
        raise FileNotFoundError(f"Input path does not exist: {root}")
    if not root.is_dir():
        raise NotADirectoryError(f"Input path must be a directory: {root}")

    result = ScanResult(input_path=str(root))
    media_dirs: set[str] = set()
    extension_counts: Counter[str] = Counter()

    for directory in sorted(path for path in root.rglob("*") if path.is_dir()):
        if directory.name.lower() in MEDIA_DIR_NAMES:
            media_dirs.add(str(directory))

    for file_path in sorted(path for path in root.rglob("*") if path.is_file()):
        suffix = file_path.suffix.lower()
        extension_counts[suffix or "<no extension>"] += 1
        if suffix in CHAT_EXTENSIONS:
            result.chat_files.append(str(file_path))
        elif suffix in VOICE_EXTENSIONS:
            result.voice_files.append(str(file_path))
            media_dirs.add(str(file_path.parent))
        elif suffix in IMAGE_EXTENSIONS:
            result.image_files.append(str(file_path))
            media_dirs.add(str(file_path.parent))
        elif suffix in VIDEO_EXTENSIONS:
            result.video_files.append(str(file_path))
            media_dirs.add(str(file_path.parent))
        elif suffix in OTHER_FILE_EXTENSIONS:
            result.other_media_files.append(str(file_path))
        else:
            result.unknown_files.append(str(file_path))

    result.media_dirs = sorted(media_dirs)
    result.format_guess = build_format_guess(result, extension_counts)
    return result


def build_format_guess(result: ScanResult, extension_counts: Counter[str]) -> list[str]:
    guesses: list[str] = []
    if result.chat_files:
        chat_exts = sorted({Path(path).suffix.lower() or "<no extension>" for path in result.chat_files})
        guesses.append(f"chat record candidates: {', '.join(chat_exts)}")
    else:
        guesses.append("no recognized chat record files found")
    if result.voice_files:
        voice_exts = sorted({Path(path).suffix.lower() for path in result.voice_files})
        guesses.append(f"voice candidates: {', '.join(voice_exts)}")
    else:
        guesses.append("no real voice/audio files detected")
    if result.unknown_files:
        unknown_exts = sorted({Path(path).suffix.lower() or '<no extension>' for path in result.unknown_files})
        guesses.append(f"unknown extensions preserved for review: {', '.join(unknown_exts)}")
    guesses.append(
        "extension counts: "
        + ", ".join(f"{suffix}={count}" for suffix, count in sorted(extension_counts.items()))
    )
    return guesses


def format_scan_report(result: ScanResult) -> str:
    lines = [
        f"Input: {result.input_path}",
        "",
        f"Chat record files ({len(result.chat_files)}):",
        *[f"  - {path}" for path in result.chat_files],
        "",
        f"Media directories ({len(result.media_dirs)}):",
        *[f"  - {path}" for path in result.media_dirs],
        "",
        f"Suspected voice files ({len(result.voice_files)}):",
        *[f"  - {path}" for path in result.voice_files],
        "",
        f"Suspected images ({len(result.image_files)}):",
        *[f"  - {path}" for path in result.image_files],
        "",
        f"Suspected videos ({len(result.video_files)}):",
        *[f"  - {path}" for path in result.video_files],
        "",
        f"Suspected files/attachments ({len(result.other_media_files)}):",
        *[f"  - {path}" for path in result.other_media_files],
        "",
        f"Unrecognized files ({len(result.unknown_files)}):",
        *[f"  - {path}" for path in result.unknown_files],
        "",
        "Initial format guess:",
        *[f"  - {item}" for item in result.format_guess],
    ]
    return "\n".join(lines)
