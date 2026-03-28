# Wine Pitch Agent Flat

This is the flattened version of the hosted app.

All project files are in one folder with no subfolders so it is easier to upload manually.

The app now supports:
- uploading one, two, or all three workbook files at once
- retaining the last uploaded `Clients`, `Inventory`, and `Sales` file on the server
- reusing retained files on later analyses until a newer version of that specific workbook is uploaded

## Run locally

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app_main:app --reload
```

Then open `http://127.0.0.1:8000`.

## Deploy

Use this start command:

```bash
uvicorn app_main:app --host 0.0.0.0 --port $PORT
```
