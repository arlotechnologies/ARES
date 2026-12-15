"""Spreadsheets as plain CSV files inside the allowed folders. Opens in Excel, needs no account."""
from __future__ import annotations

import csv
from pathlib import Path

from ..tools.files import clean_name, default_parent, find_files

CONNECTOR = {
    "name": "sheets",
    "title": "Spreadsheets",
    "description": "Add rows to and read CSV spreadsheets in your allowed folders.",
    "note": "Works with .csv files, which Excel and Google Sheets both open. Online Google Sheets needs a sign-in connector.",
}


def _resolve(args, ctx) -> dict:
    name = clean_name(args["sheet"])
    if not name.lower().endswith(".csv"):
        name += ".csv"
    try:
        path = find_files(name, ctx)[0]
    except Exception:
        path = str(default_parent(ctx) / name)          # a new sheet is created on the first row
    return {**args, "sheet": path}


def register(api) -> None:
    def add_row(args, ctx):
        path = Path(args["sheet"])
        new = not path.exists()
        with path.open("a", newline="", encoding="utf-8-sig" if new else "utf-8") as handle:
            csv.writer(handle).writerow([str(v) for v in args["values"]])
        ctx.desk.last_file = str(path)
        return api.ok(f"Added a row to {path.name}." + (" I created the sheet." if new else ""))

    def read(args, ctx):
        path = Path(args["sheet"])
        if not path.is_file():
            raise api.fail(f"I couldn't find the sheet {path.name}.")
        with path.open(newline="", encoding="utf-8-sig") as handle:
            rows = list(csv.reader(handle))
        if not rows:
            return api.ok(f"{path.name} is empty.", data=[])
        last = rows[-3:]
        spoken = "; ".join(", ".join(row) for row in last)
        return api.ok(f"{path.name} has {len(rows)} rows. The last ones: {spoken}"[:900], data=rows[-50:])

    sheet = {"type": "string", "maxLength": 120}
    _register(api, "sheet_add_row", "Add one row of values to a CSV spreadsheet", "reversible", add_row,
              lambda a: f"Add the row {', '.join(map(str, a.get('values', [])))[:120]} to {Path(a.get('sheet', 'sheet')).name}?",
              {"sheet": sheet, "values": {"type": "array", "items": {"type": "any"}}}, ("sheet", "values"),
              ("add a row to expenses with coffee and 120",))
    _register(api, "sheet_read", "Read the last rows of a CSV spreadsheet aloud", "read_only", read,
              lambda a: f"Read {Path(a.get('sheet', 'sheet')).name}?", {"sheet": sheet}, ("sheet",),
              ("read my expenses sheet",))


def _register(api, name, description, risk, run, preview, params, required, examples) -> None:
    api.tool(name=name, description=description, risk=risk, permission="files", run=run, preview=preview,
             params=params, required=required, path_params=("sheet",), examples=examples, resolve=_resolve)
