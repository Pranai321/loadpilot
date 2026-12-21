"""Separates what someone wrote in an email from the earlier messages it quotes."""

import re
from dataclasses import dataclass

WROTE = re.compile(r"\s*On\b.*\bwrote:\s*", re.IGNORECASE)
ORIGINAL_MESSAGE = re.compile(r"\s*-{2,}\s*Original Message\s*-{2,}\s*", re.IGNORECASE)
# Outlook's block. Its plain text can have stars around the names, for bold.
OUTLOOK_FROM = re.compile(r"\s*\*?From:", re.IGNORECASE)
OUTLOOK_FIELD = re.compile(r"\s*\*?(Sent|Date|To|Cc|Subject):", re.IGNORECASE)
OUTLOOK_LINE = re.compile(r"\s*_{10,}\s*")


@dataclass(frozen=True)
class SplitEmail:
    new: str
    quoted: str


def split_quotes(body: str) -> SplitEmail:
    """Everything below a marker such as "On ... wrote:" is quoted. If lines with ">" follow the
    marker, only those are, because the sender may have written below them."""
    lines = body.splitlines()
    new: list[str] = []
    quoted: list[str] = []
    position = 0
    while position < len(lines):
        length = marker_length(lines, position)
        if length > 0:
            after = position + length
            next_text = next((line for line in lines[after:] if line.strip()), "")
            end = after if is_quoted(next_text) else len(lines)
            quoted += lines[position:end]
            position = end
            continue
        line = lines[position]
        (quoted if is_quoted(line) else new).append(line)
        position += 1
    return SplitEmail("\n".join(new).strip(), "\n".join(quoted).strip())


def new_text(body: str) -> str:
    return split_quotes(body).new


def is_quoted(line: str) -> bool:
    return line.lstrip().startswith(">")


def marker_length(lines: list[str], position: int) -> int:
    """How many lines the marker that starts here has, or 0 if none starts here."""
    line = lines[position]
    if WROTE.fullmatch(line) or ORIGINAL_MESSAGE.fullmatch(line):
        return 1
    following = lines[position + 1 : position + 6]
    if following and not WROTE.fullmatch(following[0]):
        # Mail programs wrap a long "On ... wrote:" over two lines.
        if WROTE.fullmatch(f"{line} {following[0]}"):
            return 2
    if OUTLOOK_LINE.fullmatch(line) and following and OUTLOOK_FROM.match(following[0]):
        block = marker_length(lines, position + 1)
        return block + 1 if block else 0
    if OUTLOOK_FROM.match(line):
        fields = 0
        for next_line in following:
            if not OUTLOOK_FIELD.match(next_line):
                break
            fields += 1
        if fields >= 2:
            return fields + 1
    return 0
