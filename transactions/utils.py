
from pathlib import Path
import csv

from config import settings


def _read_reference_csv(file_name, required_columns):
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
    rows = _read_reference_csv(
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

def get_distributor_name_code_map():
    return {
        name: code
        for name, (code, _) in get_distributor_reference().items()
    }


def get_distributor_reference():
    distributor_reference = {}
    canonical_names = {}
    rows = _read_reference_csv(
        "distributor_master.csv",
        {"distributor_code", "canonical_name", "alias"},
    )
    for row in rows:
        distributor_code = row["distributor_code"].strip().upper()
        canonical_name = row["canonical_name"].strip()
        alias = row["alias"].strip() or canonical_name
        if not distributor_code or not canonical_name:
            raise ValueError(
                "Distributor reference rows require distributor_code and canonical_name."
            )
        if alias.casefold() in distributor_reference:
            raise ValueError(f"Duplicate distributor alias in reference: {alias}")
        existing_name = canonical_names.get(distributor_code)
        if existing_name is not None and existing_name != canonical_name:
            raise ValueError(
                f"Distributor code {distributor_code} has conflicting canonical names."
            )
        canonical_names[distributor_code] = canonical_name
        distributor_reference[alias.casefold()] = (distributor_code, canonical_name)
    return distributor_reference