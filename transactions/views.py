from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from transactions.models import DataQualityIssue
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
    DistributorSummaryReportSerializer,
    NegativeFlowsReportSerializer,
)
from transactions.services import (
    build_client_history,
    build_distributor_summary,
    build_negative_flows_report,
)


class DataQualityReportView(APIView):
    def get(self, request):
        status = request.query_params.get("status")
        allowed_statuses = {
            value for value, _label in DataQualityIssue.Status.choices
        }
        if status is not None and status not in allowed_statuses:
            raise ValidationError(
                {"status": f"Choose one of: {', '.join(sorted(allowed_statuses))}."}
            )
        issues = get_data_quality_issues(status=status)
        serializer = DataQualityReportSerializer(
            {
                "count": issues.count(),
                "issues": issues,
            }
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
