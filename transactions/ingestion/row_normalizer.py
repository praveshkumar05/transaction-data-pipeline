from datetime import datetime


NULL_VALUES = {"", "null", "none", "n/a"}


def is_missing(value):
    return value is None or str(value).strip().lower() in NULL_VALUES


def normalize_row(raw_row, source_row_number):
    row = {
        key: value.strip() if isinstance(value, str) else value
        for key, value in raw_row.items()
    }
    row["source_row_number"] = source_row_number
    return row


def parse_date(value):
    for date_format in ("%Y-%m-%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(value, date_format).date(), False
        except ValueError:
            pass

    if "/" in value:
        try:
            day_first = datetime.strptime(value, "%d/%m/%Y").date()
        except ValueError:
            day_first = None

        try:
            month_first = datetime.strptime(value, "%m/%d/%Y").date()
        except ValueError:
            month_first = None

        if day_first is not None:
            return day_first, (
                month_first is not None and day_first != month_first
            )
        if month_first is not None:
            return month_first, False

    raise ValueError("invalid date")
