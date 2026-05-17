from __future__ import annotations

from pathlib import Path

from wechat_exporter.models import Message
from wechat_exporter.utils import ensure_dir, json_dumps


def write_jsonl(messages: list[Message], path: Path) -> None:
    ensure_dir(path.parent)
    with path.open("w", encoding="utf-8") as handle:
        for message in messages:
            handle.write(json_dumps(message.to_dict()) + "\n")
