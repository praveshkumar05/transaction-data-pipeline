from transactions.models import Action, IssueType

from transactions.ingestion.row_normalizer import is_missing


def resolve_duplicate_missing_values(rows, issue_collector):
    transaction_id = rows[0]["transaction_id"]
    if is_missing(transaction_id):
        return False

    repairable_columns = {}
    conflicting_columns = set()
    for column_name in rows[0]:
        if column_name in {"source_row_number", "transaction_id"}:
            continue

        values = {
            row[column_name]
            for row in rows
            if not is_missing(row[column_name])
        }
        if len(values) > 1:
            conflicting_columns.add(column_name)
        elif len(values) == 1:
            repairable_columns[column_name] = values.pop()

    if conflicting_columns:
        related_rows = sorted(row["source_row_number"] for row in rows)
        for row in rows:
            issue_collector.add(
                row=row,
                column_name="transaction_id",
                issue_type=IssueType.DUPLICATE_ID_WITH_MISMATCH,
                message=(
                    f'Duplicate transaction ID {transaction_id} has '
                    "conflicting values in "
                    f'{", ".join(sorted(conflicting_columns))}.'
                ),
                action=Action.QUARANTINED,
                related_row_numbers=[
                    row_number
                    for row_number in related_rows
                    if row_number != row["source_row_number"]
                ],
            )
        return True

    for row in rows:
        for column_name, value in repairable_columns.items():
            if not is_missing(row[column_name]):
                continue
            row[column_name] = value
            issue_collector.add(
                row=row,
                column_name=column_name,
                issue_type=IssueType.MISSING_VALUE,
                message=(
                    f'Blank {column_name} recovered from duplicate '
                    f"transaction {transaction_id}."
                ),
                action=Action.FIXED,
                related_row_numbers=[
                    candidate["source_row_number"]
                    for candidate in rows
                    if candidate["source_row_number"] != row["source_row_number"]
                ],
            )
    return False
