from __future__ import annotations

from pathlib import Path

from wechat_exporter.media.voice_detector import DIRECT_PLAYABLE_EXTENSIONS, VOICE_EXTENSIONS
from wechat_exporter.models import Message, ScanResult
from wechat_exporter.utils import ensure_dir


def write_summary(output_dir: Path, messages: list[Message], scan_result: ScanResult) -> None:
    ensure_dir(output_dir)
    total = len(messages)
    text_count = sum(1 for message in messages if message.message_type == "text")
    voice_count = sum(1 for message in messages if message.message_type == "voice")
    exported_voice_count = sum(1 for message in messages if message.message_type == "voice" and message.voice_exported_path)
    missing_voice_count = sum(1 for message in messages if message.message_type == "voice" and message.parse_status == "voice_missing")
    failed_conversion_count = sum(1 for message in messages if message.message_type == "voice" and message.conversion_status.startswith("failed"))
    unknown_count = sum(1 for message in messages if message.message_type == "unknown")
    unsupported_formats = sorted(
        {
            message.original_format
            for message in messages
            if message.message_type == "voice"
            and message.original_format
            and message.conversion_status.startswith("failed")
        }
    )
    content = [
        "# WeChat Export Summary",
        "",
        f"- 总消息数: {total}",
        f"- 文字消息数: {text_count}",
        f"- 语音消息数: {voice_count}",
        f"- 成功导出的语音数量: {exported_voice_count}",
        f"- 缺失语音文件数量: {missing_voice_count}",
        f"- 转换失败数量: {failed_conversion_count}",
        f"- unknown 消息数量: {unknown_count}",
        "",
        "## 支持的格式",
        "",
        f"- 聊天记录: .txt, .csv, .json, .html, .htm",
        f"- 语音候选: {', '.join(sorted(VOICE_EXTENSIONS))}",
        f"- 可直接复制播放: {', '.join(sorted(DIRECT_PLAYABLE_EXTENSIONS))}",
        "- 其他语音格式: 优先用 ffmpeg 转换为 .mp3",
        "",
        "## 不支持或失败的格式",
        "",
        f"- 本次失败格式: {', '.join(unsupported_formats) if unsupported_formats else '无'}",
        f"- 本次无法识别文件数量: {len(scan_result.unknown_files)}",
        "",
        "## 当前限制",
        "",
        "- 不破解、不绕过加密、不读取输入目录外的数据。",
        "- .dat、.silk 等文件只有在 ffmpeg 能识别时才会转换；加密或专有编码文件会进入失败报告。",
        "- 未知导出格式会尽量保留原始行或原始对象，但字段拆分可能需要提供样例后增强解析器。",
        "- 只有聊天记录中能唯一匹配到本地真实语音文件时，才会生成可播放导出文件。",
    ]
    (output_dir / "summary.md").write_text("\n".join(content) + "\n", encoding="utf-8")
