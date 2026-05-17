from __future__ import annotations

import re
from pathlib import Path

VOICE_EXTENSIONS = {".amr", ".silk", ".mp3", ".m4a", ".wav", ".dat", ".aac", ".ogg", ".opus", ".caf", ".3gp"}
DIRECT_PLAYABLE_EXTENSIONS = {".mp3", ".m4a", ".wav"}
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".heic", ".heif"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v"}
OTHER_FILE_EXTENSIONS = {
    ".pdf",
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
    ".ppt",
    ".pptx",
    ".zip",
    ".rar",
    ".7z",
    ".txt",
}


def extract_paths_with_extensions(text: str, extensions: set[str]) -> list[str]:
    if not text:
        return []
    suffix_pattern = "|".join(re.escape(ext) for ext in sorted(extensions, key=len, reverse=True))
    pattern = re.compile(rf"([^\s'\"<>]+(?:{suffix_pattern}))", re.IGNORECASE)
    refs: list[str] = []
    for match in pattern.finditer(text):
        ref = match.group(1).strip(".,;，。；）)]】\"'")
        if ref:
            refs.append(ref)
    return refs


def extract_voice_references(text: str) -> list[str]:
    return extract_paths_with_extensions(text, VOICE_EXTENSIONS)


def build_voice_index(voice_files: list[str] | list[Path]) -> list[Path]:
    return [Path(item) for item in voice_files]


def find_matching_voice_file(message_texts: list[str], input_dir: Path, voice_files: list[Path]) -> tuple[Path | None, str]:
    refs: list[str] = []
    for text in message_texts:
        if text:
            refs.append(text)
            refs.extend(extract_voice_references(text))

    seen: set[str] = set()
    normalized_refs: list[str] = []
    for ref in refs:
        stripped = ref.strip().strip("\"'")
        if stripped and stripped not in seen:
            normalized_refs.append(stripped)
            seen.add(stripped)

    for ref in normalized_refs:
        candidate = Path(ref).expanduser()
        if candidate.is_absolute():
            try:
                resolved = candidate.resolve()
                if resolved.exists() and resolved.is_relative_to(input_dir.resolve()):
                    return resolved, "matched_absolute_path"
            except OSError:
                pass
        else:
            joined = (input_dir / candidate).resolve()
            try:
                if joined.exists() and joined.is_file() and joined.is_relative_to(input_dir.resolve()):
                    return joined, "matched_relative_path"
            except OSError:
                pass

    lowered_refs = [ref.replace("\\", "/").lower() for ref in normalized_refs]
    for ref in lowered_refs:
        if not ref:
            continue
        basename = Path(ref).name.lower()
        matches = [
            path
            for path in voice_files
            if path.name.lower() == basename
            or str(path).replace("\\", "/").lower().endswith(ref)
        ]
        if len(matches) == 1:
            return matches[0], "matched_filename"
        if len(matches) > 1:
            return None, f"ambiguous_voice_reference:{basename}"

    return None, "no_matching_voice_file"
