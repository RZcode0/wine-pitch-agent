from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, File, Form, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from app_config import settings
from excel_service import load_first_sheet
from llm_service import LLMError, generate_pitch_analysis
from product_resolution import COLUMN_ALIASES, build_product_profile, match_columns, pick_product_from_option_id, resolve_product, summarize_inventory_diagnostics
from scoring import build_shortlist
from storage_service import get_available_workbooks, get_workbook_paths_or_missing, persist_uploaded_files


BASE_DIR = Path(__file__).resolve().parent

app = FastAPI(title="Wine Pitch Agent")


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(BASE_DIR / "index.html")


@app.get("/styles.css")
async def styles() -> FileResponse:
    return FileResponse(BASE_DIR / "styles.css")


@app.get("/app.js")
async def script() -> FileResponse:
    return FileResponse(BASE_DIR / "app.js")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/state")
async def state() -> JSONResponse:
    return JSONResponse({"status": "ok", "workbooks": get_available_workbooks()})


@app.post("/api/analyze")
async def analyze(
    product_query: str = Form(...),
    enable_internet: str = Form("true"),
    selected_option_id: str = Form(""),
    uploaded_files: list[UploadFile] | None = File(default=None),
) -> JSONResponse:
    uploaded = uploaded_files or []
    _, unrecognized = persist_uploaded_files(uploaded)
    workbook_paths, missing = get_workbook_paths_or_missing()
    if missing:
        message = f"Missing required workbook(s): {', '.join(missing)}. Upload files containing Clients, Inventory, and Sales in the filename."
        return JSONResponse({"status": "error", "message": message, "workbooks": get_available_workbooks()}, status_code=400)

    clients_path = workbook_paths["clients"]
    inventory_path = workbook_paths["inventory"]
    sales_path = workbook_paths["sales"]

    clients_table = load_first_sheet(clients_path.read_bytes(), clients_path.name)
    inventory_table = load_first_sheet(inventory_path.read_bytes(), inventory_path.name)
    sales_table = load_first_sheet(sales_path.read_bytes(), sales_path.name)

    resolution = resolve_product(product_query, inventory_table.records, inventory_table.headers)
    if resolution.status == "needs_choice" and not selected_option_id:
        return JSONResponse(
            {
                "status": "needs_product_choice",
                "message": "Multiple plausible inventory matches were found.",
                "options": resolution.options,
                "workbooks": get_available_workbooks(),
                "upload_notes": {
                    "replaced_files": [upload.filename for upload in uploaded if upload.filename],
                    "ignored_files": unrecognized,
                },
            }
        )

    resolved_product = resolution.chosen_product
    if resolution.status == "needs_choice":
        resolved_product = pick_product_from_option_id(selected_option_id, resolution.options)
        if resolved_product is None:
            return JSONResponse(
                {
                    "status": "needs_product_choice",
                    "message": "The selected product option was not recognized.",
                    "options": resolution.options,
                    "workbooks": get_available_workbooks(),
                },
                status_code=400,
            )

    if resolved_product is None:
        inventory_column_map = match_columns(inventory_table.headers, COLUMN_ALIASES)
        resolved_product = build_product_profile(None, inventory_column_map, fallback_name=product_query)

    shortlist = build_shortlist(
        clients_records=clients_table.records,
        clients_headers=clients_table.headers,
        sales_records=sales_table.records,
        sales_headers=sales_table.headers,
        inventory_records=inventory_table.records,
        inventory_headers=inventory_table.headers,
        target_product=resolved_product,
        shortlist_size=settings.shortlist_size,
    )

    file_diagnostics = {
        "clients": {"workbook": clients_table.workbook_name, "sheet": clients_table.sheet_name, "row_count": len(clients_table.records), "headers": clients_table.headers},
        "inventory": {"workbook": inventory_table.workbook_name, "sheet": inventory_table.sheet_name, "row_count": len(inventory_table.records), "diagnostics": summarize_inventory_diagnostics(inventory_table.headers, match_columns(inventory_table.headers, COLUMN_ALIASES))},
        "sales": {"workbook": sales_table.workbook_name, "sheet": sales_table.sheet_name, "row_count": len(sales_table.records), "headers": sales_table.headers},
    }

    try:
        report_markdown = generate_pitch_analysis(
            product_query=product_query,
            resolved_product=resolved_product,
            product_resolution_notes=resolution.notes,
            shortlist=shortlist,
            file_diagnostics=file_diagnostics,
            enable_internet=enable_internet.lower() == "true",
        )
    except LLMError as error:
        return JSONResponse({"status": "error", "message": str(error)}, status_code=500)

    return JSONResponse(
        {
            "status": "ok",
            "resolved_product": resolved_product,
            "resolution_notes": resolution.notes,
            "shortlist_count": len(shortlist),
            "report_markdown": report_markdown,
            "workbooks": get_available_workbooks(),
            "upload_notes": {
                "replaced_files": [upload.filename for upload in uploaded if upload.filename],
                "ignored_files": unrecognized,
            },
        }
    )
