from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any


TEXT_ENCODINGS = ("utf-8-sig", "utf-8", "gb18030", "big5", "latin-1")


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def read_text_with_fallback(path: Path) -> str:
    last_error: Exception | None = None
    for encoding in TEXT_ENCODINGS:
        try:
            return path.read_text(encoding=encoding)
        except UnicodeDecodeError as exc:
            last_error = exc
    if last_error:
        return path.read_text(encoding="utf-8", errors="replace")
    return path.read_text(encoding="utf-8")


def json_dumps(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=False)


def stable_message_id(source_file: str, index: int, raw_content: str) -> str:
    digest = hashlib.sha1(f"{source_file}\0{index}\0{raw_content}".encode("utf-8", "replace")).hexdigest()
    return digest[:16]


def sanitize_filename(value: str, fallback: str = "unknown") -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", value or "").strip(" ._")
    cleaned = re.sub(r"\s+", "_", cleaned)
    return cleaned[:80] or fallback


def parse_timestamp(value: str | None) -> datetime | None:
    if not value:
        return None
    text = str(value).strip()
    candidates = [
        text,
        text.replace("/", "-"),
        text.replace("T", " ").replace("/", "-"),
    ]
    for candidate in candidates:
        candidate = candidate.rstrip("Z")
        for fmt in (
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d %H:%M",
            "%Y-%m-%d_%H%M%S",
            "%Y-%m-%d",
        ):
            try:
                return datetime.strptime(candidate[: len(fmt.replace("%Y", "0000").replace("%m", "00").replace("%d", "00").replace("%H", "00").replace("%M", "00").replace("%S", "00"))], fmt)
            except ValueError:
                continue
        try:
            return datetime.fromisoformat(candidate)
        except ValueError:
            pass

    match = re.search(r"(20\d{2})[-/](\d{1,2})[-/](\d{1,2})[ T_]+(\d{1,2}):?(\d{2})(?::?(\d{2}))?", text)
    if match:
        year, month, day, hour, minute, second = match.groups()
        return datetime(
            int(year),
            int(month),
            int(day),
            int(hour),
            int(minute),
            int(second or 0),
        )
    return None


def timestamp_sort_key(value: str) -> tuple[int, str]:
    parsed = parse_timestamp(value)
    if parsed:
        return (0, parsed.isoformat())
    return (1, value or "")


def timestamp_for_filename(value: str) -> str:
    parsed = parse_timestamp(value)
    if not parsed:
        return "unknown_time"
    return parsed.strftime("%Y-%m-%d_%H%M%S")


def path_display(path: Path, base: Path | None = None) -> str:
    try:
        if base:
            return str(path.resolve().relative_to(base.resolve()))
    except ValueError:
        pass
    return str(path)
