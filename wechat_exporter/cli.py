from __future__ import annotations

import argparse
import getpass
import os
import sys
from datetime import date, datetime
from pathlib import Path

from wechat_exporter.db_voice_exporter import export_wechat_db_voices, list_wechat_db_sessions
from wechat_exporter.exporters.csv_exporter import write_all_csvs
from wechat_exporter.exporters.html_index_exporter import load_messages_from_jsonl, write_index
from wechat_exporter.exporters.jsonl_exporter import write_jsonl
from wechat_exporter.exporters.summary_exporter import write_summary
from wechat_exporter.media.audio_converter import copy_or_convert_audio
from wechat_exporter.media.voice_detector import build_voice_index, find_matching_voice_file
from wechat_exporter.models import Message
from wechat_exporter.parsers import parse_file
from wechat_exporter.raw_exporter import export_raw_records
from wechat_exporter.scanner import format_scan_report, scan_input
from wechat_exporter.utils import ensure_dir, sanitize_filename, timestamp_for_filename, timestamp_sort_key
from wechat_exporter.voice_cache_exporter import export_wechat_voice_cache


def parse_iso_date(value: str) -> date:
    return date.fromisoformat(value)


def add_raw_db_key_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--raw-db-key", help="64-char hex raw DbKey captured from local WeChat")
    parser.add_argument("--raw-db-key-file", type=Path, help="Read raw DbKey from a local text file instead of the command line")
    parser.add_argument("--raw-db-key-env", help="Read raw DbKey from an environment variable name, for example WECHAT_RAW_DB_KEY")


def resolve_raw_db_key(args: argparse.Namespace) -> str:
    values: list[str] = []
    if getattr(args, "raw_db_key", None):
        values.append(str(args.raw_db_key).strip())
    if getattr(args, "raw_db_key_file", None):
        key_file = args.raw_db_key_file.expanduser().resolve()
        values.append(key_file.read_text(encoding="utf-8").strip())
    if getattr(args, "raw_db_key_env", None):
        env_name = str(args.raw_db_key_env).strip()
        env_value = os.environ.get(env_name, "").strip()
        if not env_value:
            raise RuntimeError(f"Environment variable is empty or missing: {env_name}")
        values.append(env_value)
    if len(values) != 1:
        raise RuntimeError("Provide exactly one of --raw-db-key, --raw-db-key-file, or --raw-db-key-env")
    return values[0]


def prompt_text(prompt: str, default: str | None = None, allow_empty: bool = False) -> str:
    while True:
        suffix = f" [{default}]" if default else ""
        value = input(f"{prompt}{suffix}: ").strip()
        if not value and default is not None:
            return default
        if value or allow_empty:
            return value
        print("Input required.")


def prompt_path(prompt: str, default: Path | None = None, allow_empty: bool = False) -> Path | None:
    default_text = str(default) if default else None
    value = prompt_text(prompt, default=default_text, allow_empty=allow_empty)
    if not value:
        return None
    return Path(value).expanduser().resolve()


def prompt_choice(prompt: str, options: list[str]) -> int:
    while True:
        print(prompt)
        for index, option in enumerate(options, start=1):
            print(f"  {index}. {option}")
        value = input("Choose a number: ").strip()
        try:
            choice = int(value)
        except ValueError:
            choice = 0
        if 1 <= choice <= len(options):
            return choice - 1
        print("Invalid choice.")


def detect_input_modes(input_path: Path) -> list[tuple[str, str, Path]]:
    root = input_path.expanduser().resolve()
    candidates: list[tuple[str, str, Path]] = []

    direct_db_root = root / "session" / "session.db"
    direct_media_root = root / "message" / "media_0.db"
    nested_db_root = root / "db_storage" / "session" / "session.db"
    nested_media_root = root / "db_storage" / "message" / "media_0.db"

    if direct_db_root.is_file() and direct_media_root.is_file():
        candidates.append(("db", "本地微信数据库语音导出", root))
    elif nested_db_root.is_file() and nested_media_root.is_file():
        candidates.append(("db", "本地微信数据库语音导出", root / "db_storage"))

    message_temp = root / "MessageTemp"
    if message_temp.is_dir():
        candidates.append(("voice_cache", "桌面端语音缓存导出 (*.aud.silk -> wav)", root))
    elif next(root.rglob("*.aud.silk"), None):
        candidates.append(("voice_cache", "桌面端语音缓存导出 (*.aud.silk -> wav)", root))

    if (root / "msg").is_dir() or (root / "Backup").is_dir() or (root / "db_storage").is_dir():
        candidates.append(("raw", "原始容器目录导出（可读文本 + 可播放音频）", root))

    try:
        scan_result = scan_input(root)
    except Exception:
        scan_result = None
    if scan_result and (scan_result.chat_files or scan_result.voice_files):
        candidates.append(("export", "导出目录解析（文本 + 本地 viewer）", root))

    unique: list[tuple[str, str, Path]] = []
    seen: set[tuple[str, str]] = set()
    for key, label, resolved in candidates:
        marker = (key, str(resolved))
        if marker in seen:
            continue
        seen.add(marker)
        unique.append((key, label, resolved))
    return unique


def prompt_raw_db_key_interactive() -> str:
    key_file = prompt_text("DbKey 文件路径（推荐，留空则继续）", allow_empty=True)
    if key_file:
        return Path(key_file).expanduser().resolve().read_text(encoding="utf-8").strip()
    env_name = prompt_text("环境变量名（可选，留空则继续）", allow_empty=True)
    if env_name:
        env_value = os.environ.get(env_name, "").strip()
        if not env_value:
            raise RuntimeError(f"Environment variable is empty or missing: {env_name}")
        return env_value
    return getpass.getpass("直接粘贴 raw DbKey（输入隐藏）: ").strip()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Export user-provided local WeChat chat records without network access.")
    subparsers = parser.add_subparsers(dest="command")

    scan_parser = subparsers.add_parser("scan", help="Scan input directory")
    scan_parser.add_argument("--input", required=True, type=Path)

    export_parser = subparsers.add_parser("export", help="Export messages and local viewer")
    export_parser.add_argument("--input", required=True, type=Path)
    export_parser.add_argument("--output", required=True, type=Path)
    export_parser.add_argument("--default-view", choices=["all", "text", "voice", "unknown"], default="voice")

    raw_export_parser = subparsers.add_parser("export-raw", help="Export readable text and playable audio from a raw WeChat container directory")
    raw_export_parser.add_argument("--input", required=True, type=Path)
    raw_export_parser.add_argument("--output", required=True, type=Path)
    raw_export_parser.add_argument("--modified-on", type=parse_iso_date, help="Only include files modified on YYYY-MM-DD")

    voice_export_parser = subparsers.add_parser("export-wechat-voices", help="Export WeChat chat voice cache (*.aud.silk) to wav")
    voice_export_parser.add_argument("--input", required=True, type=Path, help="Message directory or MessageTemp directory")
    voice_export_parser.add_argument("--output", required=True, type=Path)

    wizard_parser = subparsers.add_parser("wizard", help="Interactive self-serve flow that detects the input path and runs the matching export")
    wizard_parser.add_argument("--input", type=Path, help="Known local path; if omitted the wizard will ask")

    list_db_parser = subparsers.add_parser("list-wechat-db-sessions", help="List active WeChat DB sessions and voice counts")
    list_db_parser.add_argument("--db-root", required=True, type=Path, help="db_storage directory under xwechat_files/<wxid>/db_storage")
    add_raw_db_key_arguments(list_db_parser)
    list_db_parser.add_argument("--contains", help="Filter display names, usernames, remarks, or aliases by substring")
    list_db_parser.add_argument("--only-with-voice", action="store_true", help="Only show sessions that currently have voice rows")

    export_db_parser = subparsers.add_parser("export-wechat-db-voices", help="Export voice messages from encrypted local WeChat DB storage")
    export_db_parser.add_argument("--db-root", required=True, type=Path, help="db_storage directory under xwechat_files/<wxid>/db_storage")
    add_raw_db_key_arguments(export_db_parser)
    export_db_parser.add_argument("--output", required=True, type=Path)
    export_db_parser.add_argument("--session", dest="sessions", action="append", required=True, help="Session display name or username; repeat for multiple sessions")
    export_db_parser.add_argument("--sample-rate", type=int, default=24000)
    export_db_parser.add_argument("--keep-decrypted-temp", action="store_true")

    index_parser = subparsers.add_parser("build-index", help="Build local HTML viewer from output/all_messages.jsonl")
    index_parser.add_argument("--output", required=True, type=Path)
    index_parser.add_argument("--default-view", choices=["all", "text", "voice", "unknown"], default="voice")
    return parser


def parse_messages(input_dir: Path, chat_files: list[str], unknown_files: list[str]) -> list[Message]:
    messages: list[Message] = []
    parse_candidates = [Path(path) for path in chat_files] + [Path(path) for path in unknown_files]
    for path in parse_candidates:
        try:
            messages.extend(parse_file(path))
        except Exception as exc:  # Keep the export moving and preserve the failure as a message.
            messages.append(
                Message(
                    message_id=f"parse_error_{len(messages) + 1}",
                    conversation=path.stem,
                    message_type="unknown",
                    raw_content=f"<parse error: {path.name}>",
                    source_file=str(path),
                    parse_status="error",
                    error_message=str(exc),
                )
            )
    return sorted(messages, key=lambda message: timestamp_sort_key(message.timestamp))


def export_voice_messages(messages: list[Message], input_dir: Path, output_dir: Path, voice_files: list[str]) -> None:
    voice_index = build_voice_index(voice_files)
    voices_dir = ensure_dir(output_dir / "voices")
    sequence = 1
    for message in messages:
        if message.message_type != "voice":
            continue
        matched, reason = find_matching_voice_file(
            [message.voice_original_path, message.media_original_path, message.raw_content],
            input_dir.resolve(),
            voice_index,
        )
        if not matched:
            message.parse_status = "voice_missing"
            message.conversion_status = "missing"
            message.error_message = f"Voice file not found: {reason}"
            continue
        message.voice_original_path = str(matched)
        message.media_original_path = str(matched)
        output_stem = "_".join(
            [
                timestamp_for_filename(message.timestamp),
                sanitize_filename(message.sender, "unknown_sender"),
                f"{sequence:04d}",
            ]
        )
        sequence += 1
        result = copy_or_convert_audio(matched, voices_dir, output_stem)
        message.voice_exported_path = result["exported_path"]
        message.original_format = result["original_format"]
        message.exported_format = result["exported_format"]
        message.conversion_status = result["conversion_status"]
        if result["error_message"]:
            message.error_message = result["error_message"]


def run_scan(args: argparse.Namespace) -> int:
    result = scan_input(args.input)
    print(format_scan_report(result))
    return 0


def run_export(args: argparse.Namespace) -> int:
    input_dir = args.input.expanduser().resolve()
    output_dir = ensure_dir(args.output.expanduser().resolve())
    scan_result = scan_input(input_dir)
    messages = parse_messages(input_dir, scan_result.chat_files, scan_result.unknown_files)
    export_voice_messages(messages, input_dir, output_dir, scan_result.voice_files)
    write_jsonl(messages, output_dir / "all_messages.jsonl")
    write_all_csvs(messages, output_dir)
    write_summary(output_dir, messages, scan_result)
    write_index(output_dir, messages, default_view=args.default_view)
    print(f"Export complete: {output_dir}")
    print(f"Messages: {len(messages)}")
    print(f"Voice messages: {sum(1 for message in messages if message.message_type == 'voice')}")
    print(f"Exported voices: {sum(1 for message in messages if message.voice_exported_path)}")
    return 0


def run_export_raw(args: argparse.Namespace) -> int:
    input_dir = args.input.expanduser().resolve()
    output_dir = ensure_dir(args.output.expanduser().resolve())
    result = export_raw_records(input_dir, output_dir, args.modified_on)
    print(f"Raw export complete: {output_dir}")
    print(f"Scanned files: {result.scanned_files}")
    print(f"Exported audio files: {len(result.audio_rows)}")
    print(f"Exported text files: {len(result.text_rows)}")
    return 0


def run_export_wechat_voices(args: argparse.Namespace) -> int:
    input_dir = args.input.expanduser().resolve()
    output_dir = ensure_dir(args.output.expanduser().resolve())
    result = export_wechat_voice_cache(input_dir, output_dir)
    print(f"WeChat voice export complete: {output_dir}")
    print(f"Scanned silk files: {result.scanned_files}")
    print(f"Exported wav files: {result.exported_files}")
    print(f"Failed files: {result.failed_files}")
    return 0


def run_wizard(args: argparse.Namespace) -> int:
    input_path = args.input.expanduser().resolve() if args.input else prompt_path("输入你要处理的本地路径")
    if input_path is None:
        raise RuntimeError("Missing input path.")
    if not input_path.exists():
        raise FileNotFoundError(f"Input path does not exist: {input_path}")

    candidates = detect_input_modes(input_path)
    if not candidates:
        print(f"无法识别这个路径适合哪种流程: {input_path}")
        print("你可以改用 scan/export/export-raw/export-wechat-voices/export-wechat-db-voices 这些明确命令。")
        return 2

    if len(candidates) == 1:
        mode_key, mode_label, resolved_input = candidates[0]
        print(f"检测结果: {mode_label}")
    else:
        options = [f"{label} -> {resolved}" for _, label, resolved in candidates]
        choice = prompt_choice("检测到多个可用流程：", options)
        mode_key, mode_label, resolved_input = candidates[choice]

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    if mode_key == "db":
        raw_db_key = prompt_raw_db_key_interactive()
        keyword = prompt_text("会话筛选关键词（留空则列出全部含语音会话）", allow_empty=True)
        sessions_result = list_wechat_db_sessions(
            db_root=resolved_input,
            raw_db_key=raw_db_key,
            contains=keyword or None,
            only_with_voice=True,
        )
        if not sessions_result["sessions"]:
            print("没有找到符合条件且含语音的会话。")
            return 1
        print("可选会话：")
        for session in sessions_result["sessions"]:
            print(
                " - "
                f"{session['displayName']} [{session['username']}] "
                f"voice_count={session['voiceCount']}"
            )
        sessions_text = prompt_text("输入要导出的会话名，多个用英文逗号分隔")
        sessions = [item.strip() for item in sessions_text.split(",") if item.strip()]
        default_output = Path.cwd() / f"wechat_db_voice_export_{timestamp}"
        output_dir = prompt_path("输出目录", default=default_output)
        result = export_wechat_db_voices(
            db_root=resolved_input,
            raw_db_key=raw_db_key,
            output_dir=output_dir or default_output,
            sessions=sessions,
        )
        print(f"完成: {result['outputDir']}")
        print(f"Exported wav files: {result['exportedFiles']}")
        print(f"Failed files: {result['failedFiles']}")
        return 0

    if mode_key == "voice_cache":
        default_output = Path.cwd() / f"wechat_voice_cache_export_{timestamp}"
        output_dir = prompt_path("输出目录", default=default_output)
        result = export_wechat_voice_cache(resolved_input, output_dir or default_output)
        print(f"完成: {output_dir or default_output}")
        print(f"Exported wav files: {result.exported_files}")
        print(f"Failed files: {result.failed_files}")
        return 0

    if mode_key == "raw":
        default_output = Path.cwd() / f"wechat_raw_export_{timestamp}"
        output_dir = prompt_path("输出目录", default=default_output)
        modified_on = prompt_text("只导出某一天修改的文件（YYYY-MM-DD，留空表示全部）", allow_empty=True)
        filter_date = parse_iso_date(modified_on) if modified_on else None
        result = export_raw_records(resolved_input, output_dir or default_output, filter_date)
        print(f"完成: {output_dir or default_output}")
        print(f"Scanned files: {result.scanned_files}")
        print(f"Exported audio files: {len(result.audio_rows)}")
        print(f"Exported text files: {len(result.text_rows)}")
        return 0

    default_output = Path.cwd() / f"wechat_export_{timestamp}"
    output_dir = prompt_path("输出目录", default=default_output)
    default_view = prompt_text("默认视图（all/text/voice/unknown）", default="voice")
    export_args = argparse.Namespace(input=resolved_input, output=output_dir or default_output, default_view=default_view)
    return run_export(export_args)


def run_list_wechat_db_sessions(args: argparse.Namespace) -> int:
    result = list_wechat_db_sessions(
        db_root=args.db_root,
        raw_db_key=resolve_raw_db_key(args),
        contains=args.contains,
        only_with_voice=args.only_with_voice,
    )
    print(f"DB root: {result['dbRoot']}")
    print(f"Matched sessions: {result['matchedSessions']}")
    for session in result["sessions"]:
        print(
            " - "
            f"{session['displayName']} [{session['username']}] "
            f"voice_count={session['voiceCount']} "
            f"active={'yes' if session['isActiveSession'] else 'no'}"
        )
    return 0


def run_export_wechat_db_voices(args: argparse.Namespace) -> int:
    output_dir = ensure_dir(args.output.expanduser().resolve())
    result = export_wechat_db_voices(
        db_root=args.db_root,
        raw_db_key=resolve_raw_db_key(args),
        output_dir=output_dir,
        sessions=args.sessions,
        sample_rate=args.sample_rate,
        keep_decrypted_temp=args.keep_decrypted_temp,
    )
    print(f"WeChat DB voice export complete: {result['outputDir']}")
    print(f"Exported wav files: {result['exportedFiles']}")
    print(f"Failed files: {result['failedFiles']}")
    for session in result["sessions"]:
        print(
            " - "
            f"{session['displayName']} [{session['username']}]: "
            f"exported={session['exported']} failed={session['failed']}"
        )
    return 0


def run_build_index(args: argparse.Namespace) -> int:
    output_dir = args.output.expanduser().resolve()
    messages = load_messages_from_jsonl(output_dir / "all_messages.jsonl")
    write_index(output_dir, messages, default_view=args.default_view)
    print(f"Index written: {output_dir / 'index.html'}")
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0].startswith("--"):
        argv.insert(0, "export")
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "scan":
        return run_scan(args)
    if args.command == "export":
        return run_export(args)
    if args.command == "export-raw":
        return run_export_raw(args)
    if args.command == "export-wechat-voices":
        return run_export_wechat_voices(args)
    if args.command == "wizard":
        return run_wizard(args)
    if args.command == "list-wechat-db-sessions":
        return run_list_wechat_db_sessions(args)
    if args.command == "export-wechat-db-voices":
        return run_export_wechat_db_voices(args)
    if args.command == "build-index":
        return run_build_index(args)
    parser.print_help()
    return 2
