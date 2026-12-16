from django.db.models import Count
from rest_framework.exceptions import NotFound
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from transactions.models import Action, DataQualityIssue, IssueType
from transactions.selectors import (
    get_data_quality_issues,
    get_distributor_summary_transactions,
    get_latest_stock_prices,
    get_latest_transaction_date,
    get_month_transactions,
    get_transactions_for_client,
)
from transactions.serializers import (
    ClientHistoryReportSerializer,
    DataQualityReportSerializer,
    DataQualityQueryParamsSerializer,
    DistributorSummaryReportSerializer,
    NegativeFlowsReportSerializer,
)
from transactions.services import (
    build_client_history,
    build_distributor_summary,
    build_negative_flows_report,
)


class DataQualityPagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 100


def _count_issues_by(queryset, field_name, choices):
    counts = {value: 0 for value, _label in choices}
    grouped_counts = (
        queryset.order_by()
        .values(field_name)
        .annotate(total=Count("id"))
    )
    for group in grouped_counts:
        counts[group[field_name]] = group["total"]
    return counts


class DataQualityReportView(APIView):
    def get(self, request):
        query_params = DataQualityQueryParamsSerializer(
            data=request.query_params,
        )
        query_params.is_valid(raise_exception=True)
        params = query_params.validated_data
        issues = get_data_quality_issues(
            status=params.get("status"),
            action=params.get("action"),
            issue_type=params.get("issue_type"),
            source_file=params.get("source_file"),
            ingestion_run_id=params.get("ingestion_run_id"),
        )

        paginator = DataQualityPagination()
        page = paginator.paginate_queryset(issues, request, view=self)
        total = paginator.page.paginator.count
        serializer = DataQualityReportSerializer(
            {
                "count": total,
                "summary": {
                    "total": total,
                    "by_action": _count_issues_by(
                        issues,
                        "action",
                        Action.choices,
                    ),
                    "by_issue_type": _count_issues_by(
                        issues,
                        "issue_type",
                        IssueType.choices,
                    ),
                },
                "next": paginator.get_next_link(),
                "previous": paginator.get_previous_link(),
                "issues": page,
            },
            context={"include_raw": params["include_raw"]},
        )
        return Response(serializer.data)


class DistributorSummaryView(APIView):
    def get(self, request):
        transactions = get_distributor_summary_transactions()
        latest_prices = get_latest_stock_prices()
        distributors = build_distributor_summary(transactions, latest_prices)
        serializer = DistributorSummaryReportSerializer(
            {
                "count": len(distributors),
                "valuation_method": (
                    "Latest transaction price per stock in the ingested data"
                ),
                "distributors": distributors,
            }
        )
        return Response(serializer.data)


class ClientTransactionHistoryView(APIView):
    def get(self, request, client_id):
        transactions = get_transactions_for_client(client_id)
        if not transactions:
            raise NotFound(f"Client {client_id} was not found.")

        history = build_client_history(transactions)
        serializer = ClientHistoryReportSerializer(
            {
                "client_id": client_id,
                "client_name": transactions[0].client_name,
                "transaction_count": len(history),
                "valuation_method": (
                    "Holding quantity multiplied by each transaction's price"
                ),
                "transactions": history,
            }
        )
        return Response(serializer.data)


class NegativeFlowsReportView(APIView):
    def get(self, request):
        latest_date = get_latest_transaction_date()
        if latest_date is None:
            serializer = NegativeFlowsReportSerializer(
                {
                    "month": None,
                    "count": 0,
                    "distributors": [],
                }
            )
            return Response(serializer.data)

        transactions = get_month_transactions(latest_date.year, latest_date.month)
        distributors = build_negative_flows_report(transactions)
        serializer = NegativeFlowsReportSerializer(
            {
                "month": latest_date.strftime("%Y-%m"),
                "count": len(distributors),
                "distributors": distributors,
            }
        )
        return Response(serializer.data)
