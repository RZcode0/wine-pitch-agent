from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from normalize_utils import clean_text, normalize_key, similarity, unique_preserving_order
from product_resolution import COLUMN_ALIASES, build_product_profile, match_columns


CLIENT_ALIASES = {
    "client_id": ["client id", "client number", "client", "account number", "account", "account id", "customer id"],
    "client_name": ["client name", "name", "customer name", "account name"],
    "comments": ["comment", "comments", "notes", "preferences", "likes", "dislikes"],
}

SALES_ALIASES = {
    "client_id": ["client id", "client number", "client", "account number", "account", "account id", "customer id"],
    "hed_code": ["hed", "hed code", "product code", "code", "sku", "item code"],
}

NEGATIVE_CUES = ["avoid", "does not like", "doesn't like", "dislikes", "not interested in", "no more", "never", "only buys", "budget", "too expensive", "inactive"]


@dataclass
class Candidate:
    client_id: str
    client_name: str
    heuristic_score: float
    matched_dimensions: list[str]
    direct_purchase_flags: list[str]
    related_purchase_lines: list[str]
    comment_excerpt: str
    caution_flags: list[str]
    evidence_source: str = "Local files only"


def _find_comments(record: dict[str, Any], clients_map: dict[str, str]) -> str:
    comment_column = clients_map.get("comments")
    if comment_column:
        return clean_text(record.get(comment_column))
    return ""


def _price_band_match(target_price: float | None, purchase_price: float | None) -> bool:
    if target_price is None or purchase_price is None or target_price <= 0:
        return False
    return abs(target_price - purchase_price) / target_price <= 0.25


def _purchase_similarity(target: dict[str, Any], purchase: dict[str, Any]) -> tuple[float, list[str], list[str]]:
    score = 0.0
    dims: list[str] = []
    flags: list[str] = []
    target_name = target.get("product_name", "")
    purchase_name = purchase.get("product_name", "")
    if target_name and purchase_name:
        name_similarity = similarity(target_name, purchase_name)
        if name_similarity >= 0.96:
            score += 8.0
            dims.append("same product")
            flags.append("Bought the exact or near-exact product before")
        elif name_similarity >= 0.8:
            score += 4.5
            dims.append("closely related product name")
    if target.get("producer") and similarity(target.get("producer"), purchase.get("producer")) >= 0.9:
        score += 3.5
        dims.append("same producer")
    if target.get("region") and similarity(target.get("region"), purchase.get("region")) >= 0.9:
        score += 2.5
        dims.append("same region")
    if target.get("grape") and similarity(target.get("grape"), purchase.get("grape")) >= 0.7:
        score += 2.25
        dims.append("same grape/blend family")
    if target.get("style") and similarity(target.get("style"), purchase.get("style")) >= 0.8:
        score += 2.0
        dims.append("same style")
    if _price_band_match(target.get("price"), purchase.get("price")):
        score += 2.75
        dims.append("similar price band")
        if target.get("size") and purchase.get("size") and similarity(target.get("size"), purchase.get("size")) >= 0.8:
            score += 1.25
            dims.append("similar bottle size within price band")
    return score, unique_preserving_order(dims), unique_preserving_order(flags)


def _comment_signals(target: dict[str, Any], comments: str) -> tuple[float, list[str]]:
    if not comments:
        return 0.0, []
    normalized_comments = normalize_key(comments)
    caution_flags: list[str] = []
    score = 0.0
    for term in [target.get("producer", ""), target.get("region", ""), target.get("style", ""), target.get("grape", "")]:
        normalized_term = normalize_key(term)
        if normalized_term and normalized_term in normalized_comments:
            score += 1.25
    for cue in NEGATIVE_CUES:
        if cue in normalized_comments:
            for field in ("producer", "region", "style", "grape"):
                normalized_field = normalize_key(target.get(field))
                if normalized_field and normalized_field in normalized_comments:
                    caution_flags.append(f"Client comments may conflict with target {field}")
                    score -= 6.0
            if target.get("price") and float(target["price"]) >= 100 and ("budget" in normalized_comments or "too expensive" in normalized_comments):
                caution_flags.append("Client comments suggest price sensitivity")
                score -= 5.0
    return score, unique_preserving_order(caution_flags)


def build_shortlist(
    *,
    clients_records: list[dict[str, Any]],
    clients_headers: list[str],
    sales_records: list[dict[str, Any]],
    sales_headers: list[str],
    inventory_records: list[dict[str, Any]],
    inventory_headers: list[str],
    target_product: dict[str, Any],
    shortlist_size: int,
) -> list[dict[str, Any]]:
    client_map = match_columns(clients_headers, CLIENT_ALIASES)
    sales_map = match_columns(sales_headers, SALES_ALIASES)
    inventory_map = match_columns(inventory_headers, COLUMN_ALIASES)

    inventory_by_hed: dict[str, dict[str, Any]] = {}
    for row in inventory_records:
        hed_code = clean_text(row.get(inventory_map.get("hed_code", "")))
        if hed_code:
            inventory_by_hed[normalize_key(hed_code)] = row

    clients_by_id: dict[str, dict[str, Any]] = {}
    client_id_column = client_map.get("client_id")
    for record in clients_records:
        client_id = clean_text(record.get(client_id_column, "")) if client_id_column else ""
        if client_id:
            clients_by_id[normalize_key(client_id)] = record

    candidate_map: dict[str, Candidate] = {}
    sales_client_column = sales_map.get("client_id")
    sales_hed_column = sales_map.get("hed_code")

    for sale in sales_records:
        client_id = clean_text(sale.get(sales_client_column, "")) if sales_client_column else ""
        hed_code = clean_text(sale.get(sales_hed_column, "")) if sales_hed_column else ""
        if not client_id:
            continue
        client_key = normalize_key(client_id)
        client_record = clients_by_id.get(client_key, {})
        client_name = clean_text(client_record.get(client_map.get("client_name", ""), "")) if client_map.get("client_name") else ""
        comments = _find_comments(client_record, client_map)
        purchase_row = inventory_by_hed.get(normalize_key(hed_code))
        purchase_profile = build_product_profile(purchase_row, inventory_map, fallback_name=hed_code)
        purchase_profile["hed_code"] = purchase_profile.get("hed_code") or hed_code
        purchase_score, matched_dimensions, direct_flags = _purchase_similarity(target_product, purchase_profile)
        comment_score, caution_flags = _comment_signals(target_product, comments)
        candidate = candidate_map.get(client_key)
        if candidate is None:
            candidate = Candidate(client_id, client_name, 0.0, [], [], [], comments[:260], [])
            candidate_map[client_key] = candidate
        candidate.heuristic_score += purchase_score + comment_score
        candidate.matched_dimensions = unique_preserving_order(candidate.matched_dimensions + matched_dimensions)
        candidate.direct_purchase_flags = unique_preserving_order(candidate.direct_purchase_flags + direct_flags)
        candidate.caution_flags = unique_preserving_order(candidate.caution_flags + caution_flags)
        related_label = " ".join(part for part in [purchase_profile.get("product_name", ""), purchase_profile.get("vintage", ""), purchase_profile.get("size", "")] if part).strip() or purchase_profile.get("hed_code", "")
        if related_label:
            candidate.related_purchase_lines = unique_preserving_order(candidate.related_purchase_lines + [related_label])

    ranked = sorted(candidate_map.values(), key=lambda item: item.heuristic_score, reverse=True)
    return [
        {
            "client_id": candidate.client_id,
            "client_name": candidate.client_name,
            "heuristic_score": round(candidate.heuristic_score, 3),
            "matched_dimensions": candidate.matched_dimensions,
            "direct_purchase_flags": candidate.direct_purchase_flags,
            "related_purchase_lines": candidate.related_purchase_lines[:8],
            "comment_excerpt": candidate.comment_excerpt,
            "caution_flags": candidate.caution_flags,
            "evidence_source": candidate.evidence_source,
        }
        for candidate in ranked[:shortlist_size]
    ]
