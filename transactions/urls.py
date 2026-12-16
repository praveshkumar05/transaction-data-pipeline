from django.urls import path

from transactions.views import (
    ClientTransactionHistoryView,
    DataQualityReportView,
    DistributorSummaryView,
    NegativeFlowsReportView,
)


urlpatterns = [
    path(
        "data-quality/",
        DataQualityReportView.as_view(),
        name="data-quality-report",
    ),
    path(
        "distributors/summary/",
        DistributorSummaryView.as_view(),
        name="distributor-summary",
    ),
    path(
        "clients/<str:client_id>/transactions/",
        ClientTransactionHistoryView.as_view(),
        name="client-transaction-history",
    ),
    path(
        "reports/negative-flows/",
        NegativeFlowsReportView.as_view(),
        name="negative-flows-report",
    ),
]
