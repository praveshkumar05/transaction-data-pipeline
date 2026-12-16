import csv
from pathlib import Path

from config import settings


def read_reference_csv(file_name, required_columns):
    reference_file = Path(settings.BASE_DIR) / "reference" / file_name
    with reference_file.open(newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file)
        missing_columns = required_columns - set(reader.fieldnames or [])
        if missing_columns:
            missing = ", ".join(sorted(missing_columns))
            raise ValueError(f"{reference_file} is missing columns: {missing}")
        return list(reader)


def get_stock_code_name_map():
    stock_map = {}
    rows = read_reference_csv(
        "stock_master.csv",
        {"stock_code", "stock_name"},
    )
    for row in rows:
        stock_code = row["stock_code"].strip().upper()
        stock_name = row["stock_name"].strip()
        if not stock_code or not stock_name:
            raise ValueError("Stock reference rows require stock_code and stock_name.")
        if stock_code in stock_map:
            raise ValueError(f"Duplicate stock code in reference: {stock_code}")
        stock_map[stock_code] = stock_name
    return stock_map
