from __future__ import annotations

from html.parser import HTMLParser
from pathlib import Path

from wechat_exporter.media.voice_detector import VOICE_EXTENSIONS, extract_paths_with_extensions
from wechat_exporter.models import Message
from wechat_exporter.parsers.common import build_message
from wechat_exporter.parsers.txt_parser import parse_lines
from wechat_exporter.utils import read_text_with_fallback


class ChatHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.text_parts: list[str] = []
        self.media_refs: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_lower = tag.lower()
        if tag_lower in {"script", "style"}:
            self._skip_depth += 1
            return
        if tag_lower in {"br", "p", "div", "li", "tr"}:
            self.text_parts.append("\n")
        for key, value in attrs:
            if key.lower() in {"src", "href"} and value:
                refs = extract_paths_with_extensions(value, VOICE_EXTENSIONS)
                self.media_refs.extend(refs)

    def handle_endtag(self, tag: str) -> None:
        tag_lower = tag.lower()
        if tag_lower in {"script", "style"} and self._skip_depth:
            self._skip_depth -= 1
            return
        if tag_lower in {"p", "div", "li", "tr"}:
            self.text_parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        if data.strip():
            self.text_parts.append(data)


def parse_html(path: Path) -> list[Message]:
    text = read_text_with_fallback(path)
    parser = ChatHTMLParser()
    parser.feed(text)
    lines = [line.strip() for line in "".join(parser.text_parts).splitlines() if line.strip()]
    messages = parse_lines(lines, path)

    existing_refs = "\n".join(message.raw_content for message in messages)
    extra_index = len(messages) + 1
    for ref in parser.media_refs:
        if ref and ref not in existing_refs:
            messages.append(
                build_message(
                    source_file=path,
                    index=extra_index,
                    raw_content=f"HTML audio reference: {ref}",
                    text_content="",
                    declared_type="voice",
                    voice_path=ref,
                    parse_status="parsed",
                )
            )
            extra_index += 1
    return messages
