from rest_framework import serializers


class DataQualityIssueSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    ingestion_run_id = serializers.IntegerField(
        source="source_row.ingestion_run_id"
    )
    source_file = serializers.CharField(source="source_row.source_file")
    row_number = serializers.IntegerField(source="source_row.row_number")
    transaction_id = serializers.CharField(allow_blank=True)
    column_name = serializers.CharField(allow_null=True)
    issue_type = serializers.CharField()
    message = serializers.CharField()
    action = serializers.CharField()
    status = serializers.CharField()
    related_row_numbers = serializers.SerializerMethodField()
    raw_row = serializers.JSONField(source="source_row.raw_row")

    def get_related_row_numbers(self, obj):
        return sorted(
            relation.source_row.row_number
            for relation in obj.related_source_rows.all()
        )


class DataQualityReportSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    issues = DataQualityIssueSerializer(many=True)


class DistributorSummarySerializer(serializers.Serializer):
    distributor = serializers.CharField()
    client_count = serializers.IntegerField()
    invested_value = serializers.DecimalField(max_digits=15, decimal_places=2)
    current_value = serializers.DecimalField(max_digits=15, decimal_places=2)
    net_flow = serializers.DecimalField(max_digits=15, decimal_places=2)


class DistributorSummaryReportSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    valuation_method = serializers.CharField()
    distributors = DistributorSummarySerializer(many=True)


class ClientTransactionSerializer(serializers.Serializer):
    transaction_id = serializers.CharField()
    date = serializers.DateField()
    transaction_type = serializers.CharField()
    stock_code = serializers.CharField()
    stock_name = serializers.CharField()
    quantity = serializers.IntegerField()
    price_per_unit = serializers.DecimalField(max_digits=10, decimal_places=2)
    total_value = serializers.DecimalField(max_digits=15, decimal_places=2)
    running_portfolio_value = serializers.DecimalField(
        max_digits=15,
        decimal_places=2,
    )
    review_required = serializers.BooleanField()


class ClientHistoryReportSerializer(serializers.Serializer):
    client_id = serializers.CharField()
    client_name = serializers.CharField()
    transaction_count = serializers.IntegerField()
    valuation_method = serializers.CharField()
    transactions = ClientTransactionSerializer(many=True)


class RedeemingClientSerializer(serializers.Serializer):
    client_id = serializers.CharField()
    client_name = serializers.CharField()
    redemption_value = serializers.DecimalField(max_digits=15, decimal_places=2)
    redemption_count = serializers.IntegerField()


class NegativeFlowDistributorSerializer(serializers.Serializer):
    distributor = serializers.CharField()
    purchase_value = serializers.DecimalField(max_digits=15, decimal_places=2)
    redemption_value = serializers.DecimalField(max_digits=15, decimal_places=2)
    net_flow = serializers.DecimalField(max_digits=15, decimal_places=2)
    clients = RedeemingClientSerializer(many=True)


class NegativeFlowsReportSerializer(serializers.Serializer):
    month = serializers.CharField(allow_null=True)
    count = serializers.IntegerField()
    distributors = NegativeFlowDistributorSerializer(many=True)
