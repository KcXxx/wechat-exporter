from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Message:
    message_id: str
    conversation: str = ""
    sender: str = ""
    receiver: str = ""
    timestamp: str = ""
    message_type: str = "unknown"
    raw_content: str = ""
    text_content: str = ""
    voice_original_path: str = ""
    voice_exported_path: str = ""
    voice_duration: str = ""
    media_original_path: str = ""
    source_file: str = ""
    parse_status: str = "parsed"
    error_message: str = ""
    original_format: str = ""
    exported_format: str = ""
    conversion_status: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ScanResult:
    input_path: str
    chat_files: list[str] = field(default_factory=list)
    media_dirs: list[str] = field(default_factory=list)
    voice_files: list[str] = field(default_factory=list)
    image_files: list[str] = field(default_factory=list)
    video_files: list[str] = field(default_factory=list)
    other_media_files: list[str] = field(default_factory=list)
    unknown_files: list[str] = field(default_factory=list)
    format_guess: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
