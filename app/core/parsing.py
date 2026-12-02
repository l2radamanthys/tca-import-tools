from __future__ import annotations

import csv
import io
import re
import unicodedata


def strip_accents(text: str) -> str:
    """Remove diacritical marks (accents) from Unicode text."""
    normalized = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in normalized if not unicodedata.combining(ch))


def normalize_text(
    value: str,
    *,
    trim: bool = True,
    ignore_case: bool = True,
    ignore_accents: bool = True,
    collapse_spaces: bool = True,
    ignore_punctuation: bool = False,
) -> str:
    """Normalize a cell string according to user options."""
    result = value
    if trim:
        result = result.strip()
    if ignore_accents:
        result = strip_accents(result)
    if ignore_case:
        result = result.casefold()
    if ignore_punctuation:
        result = re.sub(r"[^\w\s]", " ", result)
    if collapse_spaces:
        result = re.sub(r"\s+", " ", result).strip() if trim else re.sub(r"[ \t]+", " ", result)
    return result


def try_parse_number(value: str) -> float | None:
    """Parse numbers supporting both dot and comma decimal formats."""
    cleaned = value.strip().replace("\u00a0", "").replace(" ", "")
    if not cleaned:
        return None
    # Strip leading currency or trailing percent only if not needed; keep plain numeric
    # Handle 1.234,56 or 1,234.56
    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif "," in cleaned:
        # Single comma -> decimal separator (common in Spanish Excel)
        if cleaned.count(",") == 1:
            cleaned = cleaned.replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    try:
        return float(cleaned)
    except ValueError:
        return None


def parse_excel_table(raw_text: str, delimiter: str | None = None) -> list[list[str]]:
    """Parse tabular data pasted from Excel (TSV by default).

    Preserves empty cells within rows and pads rows to a uniform column count.
    """
    if not raw_text:
        return []

    # Normalize line endings and remove trailing blank lines added by Excel copy
    normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized.split("\n")
    while lines and lines[-1] == "":
        lines.pop()
    if not lines:
        return []

    cleaned_text = "\n".join(lines)

    if delimiter is None:
        if "\t" in cleaned_text:
            delimiter = "\t"
        elif ";" in cleaned_text:
            delimiter = ";"
        else:
            delimiter = "\t"

    reader = csv.reader(io.StringIO(cleaned_text), delimiter=delimiter)
    rows = [list(row) for row in reader]

    if not rows:
        return []

    max_cols = max((len(r) for r in rows), default=0)
    return [r + [""] * (max_cols - len(r)) for r in rows]


def parse_excel_column(raw_text: str) -> list[str]:
    """Parse a single column pasted from Excel (one item per line)."""
    if not raw_text:
        return []
    normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized.split("\n")
    while lines and lines[-1] == "":
        lines.pop()
    return [line.strip() for line in lines]
