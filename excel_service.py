from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
import xlrd

from normalize_utils import clean_text, normalize_key


@dataclass
class WorkbookTable:
    workbook_name: str
    sheet_name: str
    headers: list[str]
    records: list[dict[str, Any]]


def _find_header_row(rows: list[tuple[Any, ...]]) -> tuple[int, list[str]]:
    for index, row in enumerate(rows):
        values = [clean_text(cell) for cell in row]
        non_empty = [value for value in values if value]
        if len(non_empty) >= 2:
            return index, values
    return 0, [f"column_{i + 1}" for i in range(len(rows[0]) if rows else 1)]


def _dedupe_headers(headers: list[str]) -> list[str]:
    counts: dict[str, int] = {}
    final_headers: list[str] = []
    for position, header in enumerate(headers, start=1):
        base = normalize_key(header) or f"column_{position}"
        counts[base] = counts.get(base, 0) + 1
        final_headers.append(base if counts[base] == 1 else f"{base}_{counts[base]}")
    return final_headers


def load_first_sheet(file_bytes: bytes, workbook_name: str) -> WorkbookTable:
    suffix = Path(workbook_name).suffix.lower()
    if suffix == ".xls":
        workbook = xlrd.open_workbook(file_contents=file_bytes)
        worksheet = workbook.sheet_by_index(0)
        rows = [tuple(worksheet.row_values(index)) for index in range(worksheet.nrows)]
        sheet_name = worksheet.name
    else:
        workbook = load_workbook(filename=BytesIO(file_bytes), read_only=True, data_only=True)
        worksheet = workbook.worksheets[0]
        rows = list(worksheet.iter_rows(values_only=True))
        sheet_name = worksheet.title

    if not rows:
        return WorkbookTable(workbook_name=workbook_name, sheet_name=sheet_name, headers=[], records=[])

    header_index, raw_headers = _find_header_row(rows[:20])
    headers = _dedupe_headers(raw_headers)
    records: list[dict[str, Any]] = []
    for row in rows[header_index + 1 :]:
        if not any(clean_text(cell) for cell in row):
            continue
        values = list(row) + [None] * max(0, len(headers) - len(row))
        record = {headers[index]: values[index] if index < len(values) else None for index in range(len(headers))}
        records.append(record)

    return WorkbookTable(workbook_name=workbook_name, sheet_name=sheet_name, headers=headers, records=records)
