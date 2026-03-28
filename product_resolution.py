from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from normalize_utils import clean_text, normalize_compact, normalize_key, parse_number, similarity, tokenize


COLUMN_ALIASES = {
    "hed_code": ["hed", "hed code", "product code", "code", "sku", "item code"],
    "product_name": ["product", "product name", "wine", "item", "description", "full name", "wine name"],
    "producer": ["producer", "estate", "brand", "supplier", "maker"],
    "region": ["region", "appellation", "origin", "country", "sub region", "subregion", "area"],
    "grape": ["grape", "variety", "varietal", "blend", "varieties"],
    "style": ["style", "colour", "color", "type", "wine type"],
    "price": ["price", "unit price", "bottle price", "list price", "cost", "selling price"],
    "size": ["size", "format", "bottle size", "pack size", "volume"],
    "vintage": ["vintage", "year"],
    "cuvee": ["cuvee", "cuvée", "label", "range"],
}


@dataclass
class ProductResolution:
    status: str
    chosen_product: dict[str, Any] | None
    options: list[dict[str, Any]]
    notes: list[str]


def match_columns(headers: list[str], alias_map: dict[str, list[str]]) -> dict[str, str]:
    resolved: dict[str, str] = {}
    for canonical, aliases in alias_map.items():
        for header in headers:
            normalized_header = normalize_key(header)
            if normalized_header == canonical or normalized_header in aliases:
                resolved[canonical] = header
                break
            if any(alias in normalized_header for alias in aliases):
                resolved[canonical] = header
                break
    return resolved


def _row_value(row: dict[str, Any], column_map: dict[str, str], key: str) -> str:
    column = column_map.get(key)
    return clean_text(row.get(column)) if column else ""


def build_product_profile(row: dict[str, Any] | None, column_map: dict[str, str], *, fallback_name: str = "") -> dict[str, Any]:
    if row is None:
        return {
            "product_name": fallback_name,
            "hed_code": "",
            "producer": "",
            "region": "",
            "grape": "",
            "style": "",
            "price": None,
            "size": "",
            "vintage": "",
            "cuvee": "",
            "source": "user_input_only",
        }

    return {
        "product_name": _row_value(row, column_map, "product_name") or fallback_name,
        "hed_code": _row_value(row, column_map, "hed_code"),
        "producer": _row_value(row, column_map, "producer"),
        "region": _row_value(row, column_map, "region"),
        "grape": _row_value(row, column_map, "grape"),
        "style": _row_value(row, column_map, "style"),
        "price": parse_number(_row_value(row, column_map, "price")),
        "size": _row_value(row, column_map, "size"),
        "vintage": _row_value(row, column_map, "vintage"),
        "cuvee": _row_value(row, column_map, "cuvee"),
        "source": "inventory",
    }


def _score_product_match(query: str, row: dict[str, Any], column_map: dict[str, str]) -> float:
    query_key = normalize_key(query)
    query_compact = normalize_compact(query)
    hed_code = _row_value(row, column_map, "hed_code")
    product_name = _row_value(row, column_map, "product_name")
    producer = _row_value(row, column_map, "producer")
    region = _row_value(row, column_map, "region")
    vintage = _row_value(row, column_map, "vintage")

    if normalize_compact(hed_code) and normalize_compact(hed_code) == query_compact:
        return 10.0

    primary = similarity(query, product_name) * 5.0
    secondary = max(similarity(query, producer), similarity(query, region), similarity(query, vintage)) * 1.5
    overlap_bonus = len(set(tokenize(query_key)) & set(tokenize(product_name))) * 0.35
    if query_key and product_name and query_key in normalize_key(product_name):
        primary += 2.0
    return primary + secondary + overlap_bonus


def resolve_product(query: str, inventory_records: list[dict[str, Any]], inventory_headers: list[str]) -> ProductResolution:
    column_map = match_columns(inventory_headers, COLUMN_ALIASES)
    if not inventory_records:
        return ProductResolution("unresolved", build_product_profile(None, column_map, fallback_name=query), [], ["Inventory workbook contained no product rows."])

    scored: list[tuple[float, dict[str, Any]]] = []
    for row in inventory_records:
        score = _score_product_match(query, row, column_map)
        if score > 0:
            scored.append((score, row))

    scored.sort(key=lambda item: item[0], reverse=True)
    options: list[dict[str, Any]] = []
    for score, row in scored[:5]:
        profile = build_product_profile(row, column_map)
        profile["option_id"] = profile.get("hed_code") or normalize_compact(profile.get("product_name", ""))
        profile["match_score"] = round(score, 3)
        options.append(profile)

    if not options:
        return ProductResolution("unresolved", build_product_profile(None, column_map, fallback_name=query), [], ["No strong inventory match found."])
    if len(options) == 1 or options[0]["match_score"] >= options[1]["match_score"] + 1.5:
        return ProductResolution("resolved", options[0], options, ["Resolved directly from inventory workbook."])
    return ProductResolution("needs_choice", None, options, ["Multiple plausible inventory matches were found."])


def pick_product_from_option_id(option_id: str, options: list[dict[str, Any]]) -> dict[str, Any] | None:
    normalized = normalize_compact(option_id)
    for option in options:
        if normalize_compact(option.get("option_id", "")) == normalized:
            return option
    return None


def summarize_inventory_diagnostics(headers: list[str], column_map: dict[str, str]) -> dict[str, Any]:
    return {"headers": headers, "mapped_columns": column_map}
