from django.db.models import Max

from transactions.models import DataQualityIssue, Transaction


def get_data_quality_issues(
    status=None,
    action=None,
    issue_type=None,
    source_file=None,
    ingestion_run_id=None,
):
    issues = (
        DataQualityIssue.objects.select_related(
            "source_row",
            "source_row__ingestion_run",
        )
        .prefetch_related("related_source_rows__source_row")
        .order_by(
            "source_row__source_file",
            "source_row__row_number",
            "id",
        )
    )
    if status is not None:
        issues = issues.filter(status=status)
    if action is not None:
        issues = issues.filter(action=action)
    if issue_type is not None:
        issues = issues.filter(issue_type=issue_type)
    if source_file is not None:
        issues = issues.filter(source_row__source_file=source_file)
    if ingestion_run_id is not None:
        issues = issues.filter(
            source_row__ingestion_run_id=ingestion_run_id,
        )
    return issues


def get_distributor_summary_transactions():
    return Transaction.objects.order_by("distributor", "date", "id")


def get_latest_stock_prices():
    prices = {}
    transactions = Transaction.objects.order_by(
        "stock_code",
        "-date",
        "-source_row_number",
        "-id",
    ).only("stock_code", "price_per_unit")
    for transaction in transactions:
        prices.setdefault(transaction.stock_code, transaction.price_per_unit)
    return prices


def get_transactions_for_client(client_id):
    return list(
        Transaction.objects.filter(client_id=client_id).order_by(
            "date",
            "source_row_number",
            "id",
        )
    )


def get_latest_transaction_date():
    return Transaction.objects.aggregate(latest_date=Max("date"))["latest_date"]


def get_month_transactions(year, month):
    return Transaction.objects.filter(
        date__year=year,
        date__month=month,
    )
