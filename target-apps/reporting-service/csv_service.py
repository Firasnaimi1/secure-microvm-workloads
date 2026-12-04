"""Strict reading and validation of user-supplied CSV files."""
import csv
import io
from dataclasses import dataclass

from common.errors import ApiError
from config import MAX_COLUMNS, MAX_ROWS

DELIMITERS = {",": ",", ";": ";", "\t": "\t", "tab": "\t", "|": "|"}


@dataclass
class ParsedCsv:
    delimiter: str
    columns: list[str]
    rows: list[list[str]]


def _detect_delimiter(text: str) -> str:
    header = text.split("\n", 1)[0]
    counts = {d: header.count(d) for d in (",", ";", "\t", "|")}
    best = max(counts, key=counts.get)
    return best if counts[best] > 0 else ","


def parse_csv(raw: bytes, delimiter: str | None = None) -> ParsedCsv:
    if not raw or not raw.strip():
        raise ApiError(422, "invalid_csv", "Empty CSV file.")
    if b"\x00" in raw:
        raise ApiError(422, "invalid_csv", "Binary content rejected.")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ApiError(422, "invalid_encoding", "The CSV must be encoded in UTF-8.")

    if delimiter is None:
        delim = _detect_delimiter(text)
    elif delimiter in DELIMITERS:
        delim = DELIMITERS[delimiter]
    else:
        raise ApiError(422, "invalid_delimiter", "Allowed delimiter: , ; | tab")

    try:
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=delim, strict=True)
        records = list(reader)
    except csv.Error as exc:
        raise ApiError(422, "invalid_csv", f"Malformed CSV: {exc}")

    columns = [c.strip() for c in records[0]]
    if len(columns) > MAX_COLUMNS:
        raise ApiError(422, "invalid_csv", f"Too many columns (max {MAX_COLUMNS}).")
    if any(not c for c in columns) or len(set(columns)) != len(columns):
        raise ApiError(422, "invalid_csv", "Empty or duplicate headers.")

    rows = []
    for line_no, rec in enumerate(records[1:], start=2):
        if not any(cell.strip() for cell in rec):
            continue  # empty line
        if len(rec) > len(columns):
            raise ApiError(422, "invalid_csv", f"Line {line_no}: too many fields.")
        rows.append(rec + [""] * (len(columns) - len(rec)))
        if len(rows) > MAX_ROWS:
            raise ApiError(422, "invalid_csv", f"Too many rows (max {MAX_ROWS}).")
    if not rows:
        raise ApiError(422, "invalid_csv", "No data rows.")
    return ParsedCsv(delim, columns, rows)
