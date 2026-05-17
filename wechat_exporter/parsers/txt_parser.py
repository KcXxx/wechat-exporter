from __future__ import annotations

import re
from pathlib import Path

from wechat_exporter.models import Message
from wechat_exporter.parsers.common import build_message
from wechat_exporter.utils import read_text_with_fallback

LINE_PATTERNS = (
    re.compile(
        r"^\[(?P<timestamp>20\d{2}[-/]\d{1,2}[-/]\d{1,2}[ T]\d{1,2}:\d{2}(?::\d{2})?)\]\s*(?P<sender>[^:：]+)[:：]\s*(?P<content>.*)$"
    ),
    re.compile(
        r"^(?P<timestamp>20\d{2}[-/]\d{1,2}[-/]\d{1,2}[ T]\d{1,2}:\d{2}(?::\d{2})?)\s+(?P<sender>[^:：]+)[:：]\s*(?P<content>.*)$"
    ),
    re.compile(r"^(?P<sender>[^:：]{1,80})[:：]\s*(?P<content>.*)$"),
)


def parse_lines(lines: list[str], source_file: Path) -> list[Message]:
    messages: list[Message] = []
    for index, line in enumerate(lines, start=1):
        raw = line.strip()
        if not raw:
            continue
        timestamp = ""
        sender = ""
        content = raw
        parse_status = "partial"
        for pattern in LINE_PATTERNS:
            match = pattern.match(raw)
            if match:
                timestamp = match.groupdict().get("timestamp") or ""
                sender = (match.groupdict().get("sender") or "").strip()
                content = (match.groupdict().get("content") or "").strip()
                parse_status = "parsed"
                break
        messages.append(
            build_message(
                source_file=source_file,
                index=index,
                raw_content=raw,
                text_content=content,
                sender=sender,
                timestamp=timestamp,
                parse_status=parse_status,
            )
        )
    return messages


def parse_txt(path: Path) -> list[Message]:
    text = read_text_with_fallback(path)
    return parse_lines(text.splitlines(), path)
