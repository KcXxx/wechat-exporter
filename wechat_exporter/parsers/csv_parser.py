from __future__ import annotations

import csv
import io
from pathlib import Path

from wechat_exporter.models import Message
from wechat_exporter.parsers.common import build_message, build_message_from_record
from wechat_exporter.utils import read_text_with_fallback


def parse_csv(path: Path) -> list[Message]:
    text = read_text_with_fallback(path)
    if not text.strip():
        return []
    sample = text[:4096]
    try:
        has_header = csv.Sniffer().has_header(sample)
    except csv.Error:
        has_header = True

    messages: list[Message] = []
    if has_header:
        reader = csv.DictReader(io.StringIO(text))
        for index, record in enumerate(reader, start=1):
            messages.append(build_message_from_record(path, index, dict(record)))
    else:
        reader = csv.reader(io.StringIO(text))
        for index, row in enumerate(reader, start=1):
            raw = ",".join(row)
            messages.append(
                build_message(
                    source_file=path,
                    index=index,
                    raw_content=raw,
                    text_content=raw,
                    parse_status="partial",
                )
            )
    return messages
