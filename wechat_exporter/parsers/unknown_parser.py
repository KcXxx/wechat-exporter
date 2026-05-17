from __future__ import annotations

from pathlib import Path

from wechat_exporter.models import Message
from wechat_exporter.parsers.common import build_message
from wechat_exporter.utils import read_text_with_fallback


def parse_unknown_file(path: Path) -> list[Message]:
    try:
        text = read_text_with_fallback(path)
    except OSError as exc:
        return [
            build_message(
                source_file=path,
                index=1,
                raw_content=f"<unreadable file: {path.name}>",
                declared_type="unknown",
                parse_status="error",
                error_message=str(exc),
            )
        ]

    if "\x00" in text[:4096]:
        return [
            build_message(
                source_file=path,
                index=1,
                raw_content=f"<binary or unsupported file: {path.name}; {path.stat().st_size} bytes>",
                declared_type="unknown",
                parse_status="unknown_format",
            )
        ]

    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return []
    return [
        build_message(
            source_file=path,
            index=index,
            raw_content=line,
            text_content="",
            declared_type="unknown",
            parse_status="unknown_format",
        )
        for index, line in enumerate(lines, start=1)
    ]
