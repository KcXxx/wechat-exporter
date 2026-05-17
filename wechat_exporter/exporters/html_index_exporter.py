from __future__ import annotations

import json
from html import escape
from pathlib import Path
from urllib.parse import quote

from wechat_exporter.models import Message
from wechat_exporter.utils import ensure_dir, timestamp_sort_key


def load_messages_from_jsonl(path: Path) -> list[Message]:
    messages: list[Message] = []
    if not path.exists():
        return messages
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            messages.append(Message(**json.loads(line)))
    return messages


def audio_src(output_dir: Path, exported_path: str) -> str:
    if not exported_path:
        return ""
    exported = Path(exported_path)
    try:
        rel = exported.resolve().relative_to(output_dir.resolve())
    except ValueError:
        rel = exported.name
    return "/".join(quote(part) for part in Path(rel).parts)


def render_message(message: Message, output_dir: Path, default_view: str) -> str:
    message_type = message.message_type or "unknown"
    hidden = "" if default_view == "all" or default_view == message_type else " is-hidden"
    timestamp = escape(message.timestamp or "")
    sender = escape(message.sender or "")
    conversation = escape(message.conversation or "")
    raw = escape(message.raw_content or "")
    text = escape(message.text_content or message.raw_content or "")
    classes = f"message message-{escape(message_type)}{hidden}"

    if message_type == "voice":
        src = audio_src(output_dir, message.voice_exported_path)
        original_name = escape(Path(message.voice_original_path).name if message.voice_original_path else "")
        duration = escape(message.voice_duration or "")
        if src:
            player = f'<audio controls preload="none" src="{escape(src)}"></audio>'
        else:
            player = '<span class="missing">语音文件缺失</span>'
        body = (
            f"<div class=\"voice-meta\"><span>{timestamp}</span><span>{sender}</span><span>{conversation}</span>"
            f"<span>{duration}</span><span>{original_name}</span></div>{player}"
            f"<pre>{raw}</pre>"
        )
    elif message_type == "text":
        body = f"<div class=\"text-meta\"><span>{timestamp}</span><span>{sender}</span></div><p>{text}</p>"
    else:
        body = f"<div class=\"text-meta\"><span>{timestamp}</span><span>{sender}</span><span>{conversation}</span></div><pre>{raw}</pre>"

    sort_value = escape(message.timestamp or "")
    return f'<article class="{classes}" data-type="{escape(message_type)}" data-time="{sort_value}">{body}</article>'


def write_index(output_dir: Path, messages: list[Message], default_view: str = "voice") -> None:
    ensure_dir(output_dir)
    if default_view not in {"all", "text", "voice", "unknown"}:
        default_view = "voice"
    sorted_messages = sorted(messages, key=lambda message: timestamp_sort_key(message.timestamp))
    rows = "\n".join(render_message(message, output_dir, default_view) for message in sorted_messages)
    html = f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>WeChat Export Viewer</title>
  <style>
    :root {{
      color-scheme: light;
      --border: #d9dee7;
      --bg: #f7f8fa;
      --ink: #1f2937;
      --muted: #667085;
      --accent: #0f766e;
      --danger: #b42318;
    }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; color: var(--ink); background: var(--bg); }}
    header {{ position: sticky; top: 0; z-index: 2; padding: 14px 18px; border-bottom: 1px solid var(--border); background: #fff; }}
    h1 {{ margin: 0 0 10px; font-size: 20px; }}
    .toolbar {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }}
    button {{ border: 1px solid var(--border); background: #fff; color: var(--ink); border-radius: 6px; padding: 7px 10px; cursor: pointer; }}
    button.active {{ border-color: var(--accent); background: #e6fffb; color: #095c55; }}
    main {{ max-width: 1080px; margin: 0 auto; padding: 16px; }}
    .message {{ margin: 0 0 10px; padding: 12px; border: 1px solid var(--border); border-radius: 8px; background: #fff; }}
    .voice-meta, .text-meta {{ display: flex; flex-wrap: wrap; gap: 10px; color: var(--muted); font-size: 13px; margin-bottom: 8px; }}
    p {{ margin: 0; white-space: pre-wrap; line-height: 1.5; }}
    pre {{ margin: 8px 0 0; padding: 8px; overflow: auto; border-radius: 6px; background: #f2f4f7; white-space: pre-wrap; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; }}
    audio {{ width: min(520px, 100%); display: block; margin-top: 8px; }}
    .missing {{ color: var(--danger); font-weight: 600; }}
    .is-hidden {{ display: none; }}
  </style>
</head>
<body data-default-view="{escape(default_view)}">
  <header>
    <h1>WeChat Export Viewer</h1>
    <div class="toolbar">
      <button type="button" data-filter="all">全部消息</button>
      <button type="button" data-filter="text">只看文字</button>
      <button type="button" data-filter="voice">只看语音</button>
      <button type="button" data-filter="unknown">只看未知</button>
      <button type="button" id="sort-toggle" data-order="asc">时间排序</button>
    </div>
  </header>
  <main id="messages">
{rows}
  </main>
  <script>
    const container = document.getElementById('messages');
    const buttons = Array.from(document.querySelectorAll('[data-filter]'));
    function applyFilter(filter) {{
      for (const button of buttons) button.classList.toggle('active', button.dataset.filter === filter);
      for (const item of container.querySelectorAll('.message')) {{
        item.classList.toggle('is-hidden', !(filter === 'all' || item.dataset.type === filter));
      }}
    }}
    for (const button of buttons) {{
      button.addEventListener('click', () => applyFilter(button.dataset.filter));
    }}
    document.getElementById('sort-toggle').addEventListener('click', (event) => {{
      const button = event.currentTarget;
      const nextOrder = button.dataset.order === 'asc' ? 'desc' : 'asc';
      button.dataset.order = nextOrder;
      const items = Array.from(container.querySelectorAll('.message'));
      items.sort((a, b) => nextOrder === 'asc'
        ? a.dataset.time.localeCompare(b.dataset.time)
        : b.dataset.time.localeCompare(a.dataset.time));
      for (const item of items) container.appendChild(item);
    }});
    applyFilter(document.body.dataset.defaultView || 'voice');
  </script>
</body>
</html>
"""
    (output_dir / "index.html").write_text(html, encoding="utf-8")
