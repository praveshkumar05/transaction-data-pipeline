from django.utils import timezone

from transactions.models import (
    Action,
    DataQualityIssue,
    IssueRelatedSourceRow,
    SourceRowWithIssue,
)


class IssueCollector:
    def __init__(self):
        self.issue_specs = []

    def add(
        self,
        row,
        column_name,
        issue_type,
        message,
        action,
        related_row_numbers=None,
    ):
        self.issue_specs.append(
            {
                "source_row_number": row["source_row_number"],
                "transaction_id": row.get("transaction_id", ""),
                "column_name": column_name,
                "issue_type": issue_type,
                "message": message,
                "action": action,
                "related_row_numbers": related_row_numbers or [],
            }
        )

    def persist(
        self,
        ingestion_run,
        source_file,
        raw_rows_by_number,
        normalized_rows,
        row_outcomes,
    ):
        SourceRowWithIssue.objects.bulk_create(
            [
                SourceRowWithIssue(
                    ingestion_run=ingestion_run,
                    source_file=source_file,
                    row_number=row_number,
                    raw_row=raw_row,
                    transaction_id=normalized_rows[row_number].get(
                        "transaction_id",
                        "",
                    ),
                    outcome=row_outcomes[row_number],
                )
                for row_number, raw_row in sorted(raw_rows_by_number.items())
            ]
        )

        source_rows = {
            source_row.row_number: source_row
            for source_row in SourceRowWithIssue.objects.filter(
                ingestion_run=ingestion_run,
            )
        }
        issues = []
        for issue in self.issue_specs:
            is_fixed = issue["action"] == Action.FIXED
            issues.append(
                DataQualityIssue(
                    source_row=source_rows[issue["source_row_number"]],
                    transaction_id=issue["transaction_id"],
                    column_name=issue["column_name"],
                    issue_type=issue["issue_type"],
                    message=issue["message"],
                    action=issue["action"],
                    status=(
                        DataQualityIssue.Status.RESOLVED
                        if is_fixed
                        else DataQualityIssue.Status.OPEN
                    ),
                    resolved_by_run=ingestion_run if is_fixed else None,
                    resolved_at=timezone.now() if is_fixed else None,
                )
            )
        DataQualityIssue.objects.bulk_create(issues)

        relations = []
        for issue_model, issue_spec in zip(issues, self.issue_specs):
            for row_number in issue_spec["related_row_numbers"]:
                related_source_row = source_rows.get(row_number)
                if related_source_row is None:
                    continue
                relations.append(
                    IssueRelatedSourceRow(
                        issue=issue_model,
                        source_row=related_source_row,
                    )
                )
        IssueRelatedSourceRow.objects.bulk_create(relations)
        return source_rows
