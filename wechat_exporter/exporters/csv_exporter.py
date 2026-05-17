from __future__ import annotations

import csv
from pathlib import Path
from typing import Iterable

from wechat_exporter.models import Message
from wechat_exporter.utils import ensure_dir

ALL_MESSAGE_FIELDS = [
    "message_id",
    "conversation",
    "sender",
    "receiver",
    "timestamp",
    "message_type",
    "raw_content",
    "text_content",
    "voice_original_path",
    "voice_exported_path",
    "voice_duration",
    "media_original_path",
    "source_file",
    "parse_status",
    "error_message",
    "original_format",
    "exported_format",
    "conversion_status",
]

TEXT_FIELDS = ["conversation", "sender", "timestamp", "text_content", "raw_content", "source_file"]
VOICE_FIELDS = [
    "conversation",
    "sender",
    "timestamp",
    "duration",
    "raw_content",
    "original_voice_path",
    "exported_audio_path",
    "original_format",
    "exported_format",
    "conversion_status",
    "error_message",
]

MISSING_VOICE_FIELDS = [
    "conversation",
    "sender",
    "timestamp",
    "raw_content",
    "original_voice_path",
    "source_file",
    "error_message",
]

UNSUPPORTED_VOICE_FIELDS = [
    "conversation",
    "sender",
    "timestamp",
    "raw_content",
    "original_voice_path",
    "original_format",
    "conversion_status",
    "error_message",
]


def write_rows(path: Path, fieldnames: list[str], rows: Iterable[dict[str, str]]) -> None:
    ensure_dir(path.parent)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def write_all_csvs(messages: list[Message], output_dir: Path) -> None:
    ensure_dir(output_dir)
    write_rows(output_dir / "all_messages.csv", ALL_MESSAGE_FIELDS, (message.to_dict() for message in messages))
    write_rows(
        output_dir / "text_messages.csv",
        TEXT_FIELDS,
        (
            {
                "conversation": message.conversation,
                "sender": message.sender,
                "timestamp": message.timestamp,
                "text_content": message.text_content,
                "raw_content": message.raw_content,
                "source_file": message.source_file,
            }
            for message in messages
            if message.message_type == "text"
        ),
    )
    write_rows(
        output_dir / "voice_messages.csv",
        VOICE_FIELDS,
        (
            {
                "conversation": message.conversation,
                "sender": message.sender,
                "timestamp": message.timestamp,
                "duration": message.voice_duration,
                "raw_content": message.raw_content,
                "original_voice_path": message.voice_original_path,
                "exported_audio_path": message.voice_exported_path,
                "original_format": message.original_format,
                "exported_format": message.exported_format,
                "conversion_status": message.conversion_status,
                "error_message": message.error_message,
            }
            for message in messages
            if message.message_type == "voice"
        ),
    )
    write_rows(output_dir / "unknown_messages.csv", ALL_MESSAGE_FIELDS, (message.to_dict() for message in messages if message.message_type == "unknown"))
    write_rows(
        output_dir / "missing_voice_files.csv",
        MISSING_VOICE_FIELDS,
        (
            {
                "conversation": message.conversation,
                "sender": message.sender,
                "timestamp": message.timestamp,
                "raw_content": message.raw_content,
                "original_voice_path": message.voice_original_path,
                "source_file": message.source_file,
                "error_message": message.error_message,
            }
            for message in messages
            if message.message_type == "voice" and message.parse_status == "voice_missing"
        ),
    )
    write_rows(
        output_dir / "unsupported_voice_files.csv",
        UNSUPPORTED_VOICE_FIELDS,
        (
            {
                "conversation": message.conversation,
                "sender": message.sender,
                "timestamp": message.timestamp,
                "raw_content": message.raw_content,
                "original_voice_path": message.voice_original_path,
                "original_format": message.original_format,
                "conversion_status": message.conversion_status,
                "error_message": message.error_message,
            }
            for message in messages
            if message.message_type == "voice" and message.conversion_status.startswith("failed")
        ),
    )
