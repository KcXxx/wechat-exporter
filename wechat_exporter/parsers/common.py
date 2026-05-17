from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from wechat_exporter.media.voice_detector import (
    IMAGE_EXTENSIONS,
    OTHER_FILE_EXTENSIONS,
    VIDEO_EXTENSIONS,
    VOICE_EXTENSIONS,
    extract_paths_with_extensions,
    extract_voice_references,
)
from wechat_exporter.models import Message
from wechat_exporter.utils import stable_message_id

FIELD_ALIASES = {
    "conversation": ("conversation", "chat", "chat_name", "room", "room_name", "会话", "会话名称", "群聊", "联系人"),
    "sender": ("sender", "from", "speaker", "name", "发送人", "发件人", "昵称"),
    "receiver": ("receiver", "to", "recipient", "收件人", "接收人"),
    "timestamp": ("timestamp", "time", "date", "datetime", "created_at", "时间", "日期"),
    "content": ("text_content", "text", "content", "message", "msg", "body", "内容", "消息", "消息内容"),
    "raw_content": ("raw_content", "raw", "原始内容"),
    "message_type": ("message_type", "type", "msg_type", "msgtype", "消息类型", "类型"),
    "voice_path": ("voice_original_path", "voice_path", "audio_path", "file_path", "path", "src", "语音路径", "文件路径"),
    "duration": ("voice_duration", "duration", "voice_duration", "时长", "语音时长"),
}


def first_present(record: dict[str, Any], logical_name: str) -> str:
    aliases = FIELD_ALIASES[logical_name]
    lower_map = {str(key).lower(): key for key in record.keys()}
    for alias in aliases:
        key = lower_map.get(alias.lower())
        if key is not None and record.get(key) is not None:
            return str(record[key])
    return ""


def normalize_message_type(declared_type: str, raw_content: str, text_content: str = "") -> str:
    declared = str(declared_type or "").strip().lower()
    explicit = {
        "text": "text",
        "文本": "text",
        "文字": "text",
        "1": "text",
        "voice": "voice",
        "audio": "voice",
        "语音": "voice",
        "34": "voice",
        "image": "image",
        "img": "image",
        "图片": "image",
        "3": "image",
        "video": "video",
        "视频": "video",
        "43": "video",
        "file": "file",
        "attachment": "file",
        "文件": "file",
        "49": "file",
        "system": "system",
        "系统": "system",
        "10000": "system",
        "unknown": "unknown",
        "未知": "unknown",
    }
    if declared in explicit:
        return explicit[declared]

    probe = f"{raw_content}\n{text_content}".lower()
    if re.search(r"\[(unknown|未知|不支持)", probe):
        return "unknown"
    if "语音" in probe or "voice" in probe or "audio" in probe or extract_voice_references(probe):
        return "voice"
    if "图片" in probe or "image" in probe or extract_paths_with_extensions(probe, IMAGE_EXTENSIONS):
        return "image"
    if "视频" in probe or "video" in probe or extract_paths_with_extensions(probe, VIDEO_EXTENSIONS):
        return "video"
    if "系统消息" in probe or "system message" in probe:
        return "system"
    if "文件" in probe or "attachment" in probe or extract_paths_with_extensions(probe, OTHER_FILE_EXTENSIONS):
        return "file"
    if (raw_content or text_content).strip():
        return "text"
    return "unknown"


def build_message(
    *,
    source_file: Path,
    index: int,
    raw_content: str,
    text_content: str = "",
    conversation: str = "",
    sender: str = "",
    receiver: str = "",
    timestamp: str = "",
    declared_type: str = "",
    voice_path: str = "",
    duration: str = "",
    parse_status: str = "parsed",
    error_message: str = "",
) -> Message:
    message_type = normalize_message_type(declared_type, raw_content, text_content)
    voice_ref = voice_path or ""
    media_ref = ""
    if message_type == "voice":
        refs = extract_voice_references("\n".join([voice_path, raw_content, text_content]))
        if refs and not voice_ref:
            voice_ref = refs[0]
        media_ref = voice_ref
    elif message_type == "image":
        refs = extract_paths_with_extensions(raw_content, IMAGE_EXTENSIONS)
        media_ref = refs[0] if refs else ""
    elif message_type == "video":
        refs = extract_paths_with_extensions(raw_content, VIDEO_EXTENSIONS)
        media_ref = refs[0] if refs else ""
    elif message_type == "file":
        refs = extract_paths_with_extensions(raw_content, OTHER_FILE_EXTENSIONS)
        media_ref = refs[0] if refs else ""

    if message_type == "voice" and not parse_status.startswith("voice"):
        parse_status = "parsed"
    return Message(
        message_id=stable_message_id(str(source_file), index, raw_content),
        conversation=conversation or source_file.stem,
        sender=sender,
        receiver=receiver,
        timestamp=timestamp,
        message_type=message_type,
        raw_content=raw_content,
        text_content=text_content if message_type == "text" else "",
        voice_original_path=voice_ref if message_type == "voice" else "",
        voice_duration=duration,
        media_original_path=media_ref,
        source_file=str(source_file),
        parse_status=parse_status,
        error_message=error_message,
    )


def build_message_from_record(source_file: Path, index: int, record: dict[str, Any]) -> Message:
    raw = first_present(record, "raw_content") or json.dumps(record, ensure_ascii=False, sort_keys=False)
    content = first_present(record, "content")
    return build_message(
        source_file=source_file,
        index=index,
        raw_content=raw,
        text_content=content,
        conversation=first_present(record, "conversation"),
        sender=first_present(record, "sender"),
        receiver=first_present(record, "receiver"),
        timestamp=first_present(record, "timestamp"),
        declared_type=first_present(record, "message_type"),
        voice_path=first_present(record, "voice_path"),
        duration=first_present(record, "duration"),
    )
