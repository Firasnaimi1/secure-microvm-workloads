"""Lecture et validation stricte des CSV fournis par l'utilisateur."""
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
        raise ApiError(422, "invalid_csv", "Fichier CSV vide.")
    if b"\x00" in raw:
        raise ApiError(422, "invalid_csv", "Contenu binaire refusé.")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ApiError(422, "invalid_encoding", "Le CSV doit être encodé en UTF-8.")

    if delimiter is None:
        delim = _detect_delimiter(text)
    elif delimiter in DELIMITERS:
        delim = DELIMITERS[delimiter]
    else:
        raise ApiError(422, "invalid_delimiter", "Séparateur autorisé : , ; | tab")

    try:
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=delim, strict=True)
        records = list(reader)
    except csv.Error as exc:
        raise ApiError(422, "invalid_csv", f"CSV mal formé : {exc}")

    columns = [c.strip() for c in records[0]]
    if len(columns) > MAX_COLUMNS:
        raise ApiError(422, "invalid_csv", f"Trop de colonnes (max {MAX_COLUMNS}).")
    if any(not c for c in columns) or len(set(columns)) != len(columns):
        raise ApiError(422, "invalid_csv", "En-têtes vides ou dupliqués.")

    rows = []
    for line_no, rec in enumerate(records[1:], start=2):
        if not any(cell.strip() for cell in rec):
            continue  # ligne vide
        if len(rec) > len(columns):
            raise ApiError(422, "invalid_csv", f"Ligne {line_no} : trop de champs.")
        rows.append(rec + [""] * (len(columns) - len(rec)))
        if len(rows) > MAX_ROWS:
            raise ApiError(422, "invalid_csv", f"Trop de lignes (max {MAX_ROWS}).")
    if not rows:
        raise ApiError(422, "invalid_csv", "Aucune ligne de données.")
    return ParsedCsv(delim, columns, rows)
