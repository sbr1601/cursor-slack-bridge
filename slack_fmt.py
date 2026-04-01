"""Convert standard markdown to Slack mrkdwn."""

from __future__ import annotations

import re

_BOLD_OPEN = "\x00\x01BO\x00"
_BOLD_CLOSE = "\x00\x01BC\x00"


def md_to_mrkdwn(text: str) -> str:
    """Best-effort conversion from markdown to Slack mrkdwn."""
    lines = text.split("\n")
    result: list[str] = []
    in_code_block = False

    i = 0
    while i < len(lines):
        line = lines[i]

        if line.strip().startswith("```"):
            if not in_code_block:
                result.append("```")
                in_code_block = True
            else:
                result.append("```")
                in_code_block = False
            i += 1
            continue

        if in_code_block:
            result.append(line)
            i += 1
            continue

        if i + 1 < len(lines) and _is_table_separator(lines[i + 1]):
            table_lines = _collect_table(lines, i)
            result.extend(_format_table(table_lines))
            i += len(table_lines)
            continue

        line = _convert_line(line)
        result.append(line)
        i += 1

    return "\n".join(result)


def _convert_line(line: str) -> str:
    heading_match = re.match(r"^(#{1,6})\s+(.+)$", line)
    if heading_match:
        return f"*{_convert_inline(heading_match.group(2).strip())}*"

    if re.match(r"^[-*_]{3,}\s*$", line.strip()):
        return "———"

    return _convert_inline(line)


def _convert_inline(text: str) -> str:
    # Protect code spans
    code_spans: list[str] = []

    def _save_code(m: re.Match) -> str:
        code_spans.append(m.group(0))
        return f"\x00CODE{len(code_spans) - 1}\x00"

    text = re.sub(r"`[^`]+`", _save_code, text)

    # Links [text](url) → <url|text>  (must run before bold/italic to avoid mangling)
    text = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", r"<\2|\1>", text)
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"<\2|\1>", text)

    # Bold+italic ***text*** → placeholder bold + italic
    text = re.sub(r"\*{3}(.+?)\*{3}", rf"{_BOLD_OPEN}_\1_{_BOLD_CLOSE}", text)

    # Bold **text** → placeholder (so italic pass doesn't touch it)
    text = re.sub(r"\*{2}(.+?)\*{2}", rf"{_BOLD_OPEN}\1{_BOLD_CLOSE}", text)

    # Italic *text* → _text_ (only remaining single asterisks)
    text = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"_\1_", text)

    # Restore bold placeholders to Slack bold *text*
    text = text.replace(_BOLD_OPEN, "*").replace(_BOLD_CLOSE, "*")

    # Strikethrough ~~text~~ → ~text~
    text = re.sub(r"~~(.+?)~~", r"~\1~", text)

    # Restore code spans
    for idx, code in enumerate(code_spans):
        text = text.replace(f"\x00CODE{idx}\x00", code)

    return text


def _is_table_separator(line: str) -> bool:
    stripped = line.strip()
    return bool(re.match(r"^\|?[\s\-:|]+\|[\s\-:|]+\|?$", stripped))


def _collect_table(lines: list[str], start: int) -> list[str]:
    table: list[str] = []
    for i in range(start, len(lines)):
        line = lines[i].strip()
        if "|" in line:
            table.append(line)
        else:
            break
    return table


def _format_table(table_lines: list[str]) -> list[str]:
    """Convert markdown table to compact Slack-friendly list format."""
    rows: list[list[str]] = []
    headers: list[str] = []
    for line in table_lines:
        if _is_table_separator(line):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        cells = [_convert_inline(c) for c in cells]
        if not headers:
            headers = cells
        else:
            rows.append(cells)

    if not rows:
        return table_lines

    result: list[str] = []

    if len(headers) <= 3 and all(_cell_is_short(r, headers) for r in rows):
        # Compact: one line per row with bold labels
        for row in rows:
            parts = []
            for j, cell in enumerate(row):
                if j < len(headers):
                    parts.append(f"*{headers[j]}:* {cell}")
                else:
                    parts.append(cell)
            result.append("  ".join(parts))
    else:
        for row in rows:
            entry_parts = []
            for j, cell in enumerate(row):
                if j < len(headers) and cell:
                    entry_parts.append(f"*{headers[j]}:* {cell}")
                elif cell:
                    entry_parts.append(cell)
            result.append(" | ".join(entry_parts))

    return result


def _cell_is_short(row: list[str], headers: list[str]) -> bool:
    total = sum(len(c) for c in row) + sum(len(h) for h in headers)
    return total < 120
