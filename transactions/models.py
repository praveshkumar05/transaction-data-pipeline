from django.db import models
from django.utils import timezone


class IssueType(models.TextChoices):
    DUPLICATE_ID = "duplicate_id"
    DUPLICATE_ID_WITH_MISMATCH = "duplicate_id_mismatch"
    INVALID_DATE = "invalid_date"
    AMBIGUOUS_DATE = "ambiguous_date"
    INVALID_NUMBER = "invalid_number"
    MISSING_VALUE = "missing_value"
    INVALID_VALUE = "invalid_value"
    VALUE_MISMATCH = "value_mismatch"
    CODE_NAME_MISMATCH = "code_name_mismatch"
    UNKNOWN_DISTRIBUTOR = "unknown_distributor"
    UNKNOWN_FUND_TYPE = "unknown_fund_type"
    UNKNOWN_TRANSACTION_TYPE = "unknown_transaction_type"
    UNKNOWN_STOCK_CODE = "unknown_stock_code"
    DISTRIBUTOR_ALIAS = "distributor_alias"


class Action(models.TextChoices):
    FIXED = "fixed"
    FLAGGED = "flagged"
    QUARANTINED = "quarantined"


class IngestionRun(models.Model):
    class Mode(models.TextChoices):
        DELTA = "delta"

    class Status(models.TextChoices):
        PROCESSING = "processing"
        COMPLETED = "completed"
        FAILED = "failed"

    source_key = models.CharField(max_length=100)
    file_name = models.CharField(max_length=255)
    content_hash = models.CharField(max_length=64)
    mode = models.CharField(
        max_length=10,
        choices=Mode.choices,
        default=Mode.DELTA,
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PROCESSING,
    )
    rows_read = models.PositiveIntegerField(default=0)
    rows_accepted = models.PositiveIntegerField(default=0)
    rows_quarantined = models.PositiveIntegerField(default=0)
    issues_fixed = models.PositiveIntegerField(default=0)
    issues_flagged = models.PositiveIntegerField(default=0)
    issues_quarantined = models.PositiveIntegerField(default=0)
    transactions_created = models.PositiveIntegerField(default=0)
    transactions_updated = models.PositiveIntegerField(default=0)
    duplicate_rows_deduplicated = models.PositiveIntegerField(default=0)
    error_message = models.TextField(blank=True)
    started_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "ingestion_runs"
        constraints = [
            models.UniqueConstraint(
                fields=["source_key", "content_hash"],
                name="uniq_ingestion_source_content",
            )
        ]


class Transaction(models.Model):
    transaction_id = models.CharField(max_length=100, unique=True)
    transaction_type = models.CharField(
        max_length=10,
        choices=[
            ("BUY", "Buy"),
            ("SELL", "Sell"),
            ("REDEMPTION", "Redemption"),
            ("PURCHASE", "Purchase"),
        ],
    )
    quantity = models.PositiveIntegerField()
    total_value = models.DecimalField(max_digits=15, decimal_places=2)
    price_per_unit = models.DecimalField(max_digits=10, decimal_places=2)
    date = models.DateField()
    client_id = models.CharField(max_length=100)
    client_name = models.CharField(max_length=100)
    stock_code = models.CharField(max_length=20)
    stock_name = models.CharField(max_length=100)
    fund_type = models.CharField(max_length=50)
    distributor = models.CharField(max_length=50)
    source_row_number = models.PositiveIntegerField()
    review_required = models.BooleanField(default=False)

    class Meta:
        db_table = "transactions"


class SourceRowWithIssue(models.Model):
    class Outcome(models.TextChoices):
        ACCEPTED = "accepted"
        DUPLICATE = "duplicate"
        QUARANTINED = "quarantined"

    ingestion_run = models.ForeignKey(
        IngestionRun,
        on_delete=models.PROTECT,
        related_name="source_rows",
    )
    source_file = models.CharField(max_length=255)
    row_number = models.PositiveIntegerField()
    raw_row = models.JSONField()
    transaction_id = models.CharField(max_length=100, blank=True)
    outcome = models.CharField(
        max_length=20,
        choices=Outcome.choices,
        default=Outcome.ACCEPTED,
    )

    class Meta:
        db_table = "source_rows_with_issues"
        constraints = [
            models.UniqueConstraint(
                fields=["ingestion_run", "row_number"],
                name="uniq_run_source_row",
            )
        ]


class DataQualityIssue(models.Model):
    class Status(models.TextChoices):
        OPEN = "open"
        RESOLVED = "resolved"
        SUPERSEDED = "superseded"

    source_row = models.ForeignKey(
        SourceRowWithIssue,
        on_delete=models.PROTECT,
        related_name="issues",
    )
    transaction_id = models.CharField(max_length=100, blank=True)
    column_name = models.CharField(max_length=100, null=True, blank=True)
    issue_type = models.CharField(max_length=30, choices=IssueType.choices)
    message = models.TextField()
    action = models.CharField(max_length=20, choices=Action.choices)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.OPEN,
    )
    resolved_by_run = models.ForeignKey(
        IngestionRun,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="resolved_issues",
    )
    created_at = models.DateTimeField(default=timezone.now)
    resolved_at = models.DateTimeField(null=True, blank=True)
    related_rows = models.ManyToManyField(
        SourceRowWithIssue,
        through="IssueRelatedSourceRow",
        related_name="related_issues",
    )

    class Meta:
        db_table = "data_quality_issues"

    @property
    def related_row_numbers(self):
        return list(
            self.related_rows.order_by("row_number").values_list(
                "row_number",
                flat=True,
            )
        )


class IssueRelatedSourceRow(models.Model):
    issue = models.ForeignKey(
        DataQualityIssue,
        on_delete=models.CASCADE,
        related_name="related_source_rows",
    )
    source_row = models.ForeignKey(
        SourceRowWithIssue,
        on_delete=models.PROTECT,
        related_name="related_to_issues",
    )

    class Meta:
        db_table = "issue_related_source_rows"
        constraints = [
            models.UniqueConstraint(
                fields=["issue", "source_row"],
                name="uniq_issue_related_source_row",
            )
        ]


class TransactionVersion(models.Model):
    transaction = models.ForeignKey(
        Transaction,
        on_delete=models.PROTECT,
        related_name="versions",
    )
    ingestion_run = models.ForeignKey(
        IngestionRun,
        on_delete=models.PROTECT,
        related_name="transaction_versions",
    )
    source_row = models.ForeignKey(
        SourceRowWithIssue,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="transaction_versions",
    )
    version_number = models.PositiveIntegerField()
    transaction_type = models.CharField(max_length=10)
    quantity = models.PositiveIntegerField()
    total_value = models.DecimalField(max_digits=15, decimal_places=2)
    price_per_unit = models.DecimalField(max_digits=10, decimal_places=2)
    date = models.DateField()
    client_id = models.CharField(max_length=100)
    client_name = models.CharField(max_length=100)
    stock_code = models.CharField(max_length=20)
    stock_name = models.CharField(max_length=100)
    fund_type = models.CharField(max_length=50)
    distributor = models.CharField(max_length=50)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "transaction_versions"
        constraints = [
            models.UniqueConstraint(
                fields=["transaction", "version_number"],
                name="uniq_transaction_version",
            )
        ]
