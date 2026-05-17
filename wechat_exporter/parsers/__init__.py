from __future__ import annotations

from pathlib import Path

from wechat_exporter.models import Message
from wechat_exporter.parsers.csv_parser import parse_csv
from wechat_exporter.parsers.html_parser import parse_html
from wechat_exporter.parsers.json_parser import parse_json
from wechat_exporter.parsers.txt_parser import parse_txt
from wechat_exporter.parsers.unknown_parser import parse_unknown_file


def parse_file(path: Path) -> list[Message]:
    suffix = path.suffix.lower()
    if suffix == ".txt":
        return parse_txt(path)
    if suffix == ".csv":
        return parse_csv(path)
    if suffix == ".json":
        return parse_json(path)
    if suffix in {".html", ".htm"}:
        return parse_html(path)
    return parse_unknown_file(path)
