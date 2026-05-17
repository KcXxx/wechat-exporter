from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable

from wechat_exporter.models import Message
from wechat_exporter.parsers.common import build_message, build_message_from_record
from wechat_exporter.utils import read_text_with_fallback

MESSAGE_CONTAINER_KEYS = ("messages", "chat_records", "records", "data", "items")


def iter_records(data: Any) -> Iterable[Any]:
    if isinstance(data, list):
        yield from data
        return
    if isinstance(data, dict):
        for key in MESSAGE_CONTAINER_KEYS:
            value = data.get(key)
            if isinstance(value, list):
                yield from value
                return
        yield data
        return
    yield data


def parse_json(path: Path) -> list[Message]:
    text = read_text_with_fallback(path)
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        return [
            build_message(
                source_file=path,
                index=1,
                raw_content=text,
                declared_type="unknown",
                parse_status="error",
                error_message=f"JSON parse error: {exc}",
            )
        ]

    messages: list[Message] = []
    for index, record in enumerate(iter_records(data), start=1):
        if isinstance(record, dict):
            messages.append(build_message_from_record(path, index, record))
        else:
            raw = json.dumps(record, ensure_ascii=False)
            messages.append(
                build_message(
                    source_file=path,
                    index=index,
                    raw_content=raw,
                    declared_type="unknown",
                    parse_status="unknown_record",
                )
            )
    return messages
