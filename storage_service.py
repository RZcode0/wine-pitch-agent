from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from normalize_utils import normalize_key


BASE_DIR = Path(__file__).resolve().parent
STATE_PATH = BASE_DIR / ".stored_workbooks.json"

REQUIRED_WORKBOOKS = {
    "clients": "Clients",
    "inventory": "Inventory",
    "sales": "Sales",
}


def _classify_workbook(filename: str) -> str | None:
    normalized = normalize_key(filename)
    for key in REQUIRED_WORKBOOKS:
        if key in normalized:
            return key
    return None


def _stored_filename(workbook_key: str, original_filename: str) -> str:
    extension = Path(original_filename).suffix.lower() or ".xlsx"
    return f".stored_{workbook_key}{extension}"


def load_state() -> dict[str, Any]:
    if not STATE_PATH.exists():
        return {}
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def save_state(state: dict[str, Any]) -> None:
    STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")


def persist_uploaded_files(uploaded_files: list[Any]) -> tuple[dict[str, Any], list[str]]:
    state = load_state()
    unrecognized: list[str] = []

    for upload in uploaded_files:
        filename = upload.filename or ""
        workbook_key = _classify_workbook(filename)
        if workbook_key is None:
            unrecognized.append(filename or "unnamed file")
            continue

        contents = upload.file.read()
        storage_name = _stored_filename(workbook_key, filename)
        storage_path = BASE_DIR / storage_name
        storage_path.write_bytes(contents)

        state[workbook_key] = {
            "original_filename": filename,
            "stored_filename": storage_name,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }

    save_state(state)
    return state, unrecognized


def get_available_workbooks() -> dict[str, dict[str, Any]]:
    state = load_state()
    available: dict[str, dict[str, Any]] = {}
    for key, label in REQUIRED_WORKBOOKS.items():
        item = state.get(key)
        if not item:
            available[key] = {"label": label, "present": False}
            continue
        path = BASE_DIR / item["stored_filename"]
        available[key] = {
            "label": label,
            "present": path.exists(),
            "original_filename": item.get("original_filename", ""),
            "updated_at": item.get("updated_at", ""),
            "path": str(path),
        }
    return available


def get_workbook_paths_or_missing() -> tuple[dict[str, Path], list[str]]:
    available = get_available_workbooks()
    paths: dict[str, Path] = {}
    missing: list[str] = []

    for key, payload in available.items():
        if payload.get("present"):
            paths[key] = Path(payload["path"])
        else:
            missing.append(REQUIRED_WORKBOOKS[key])

    return paths, missing
