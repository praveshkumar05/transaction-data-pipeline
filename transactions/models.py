from django.db import models
from django.contrib.postgres.fields import ArrayField

class IssueType(models.TextChoices):
    DUPLICATE_ID = "duplicate_id"
    DUPLICATE_ID_WITH_MISMATCH = "duplicate_id_mismatch"
    INVALID_DATE = "invalid_date"
    AMBIGUOUS_DATE = "ambiguous_date"
    INVALID_NUMBER = "invalid_number"
    MISSING_VALUE = "missing_value"
    INVALID_VALUE = "invalid_value"        # negative quantity, unknown fund or type
    VALUE_MISMATCH = "value_mismatch"      # quantity x price != total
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

class Transaction(models.Model):  
      transaction_id = models.CharField(max_length=100, unique=True)
      transaction_type = models.CharField(max_length=10, choices=[
            ("BUY", "Buy"),
            ("SELL", "Sell"),
            ("REDEMPTION", "Redemption"),
            ("PURCHASE", "Purchase")
        ])
      quantity = models.PositiveIntegerField()
      total_value = models.DecimalField(max_digits=15, decimal_places=2)
      price_per_unit = models.DecimalField(max_digits=10, decimal_places=2)
      date = models.DateField(null=False, blank=False)
      client_id = models.CharField(max_length=100, null=False, blank=False)
      client_name = models.CharField(max_length=100, null=False, blank=False)
      stock_code = models.CharField(max_length=20)
      stock_name = models.CharField(max_length=100)
      fund_type = models.CharField(max_length=50)
      distributor = models.CharField(max_length=50)
      source_row_number = models.PositiveIntegerField()

      class Meta:
          db_table = 'transactions'
        #   unique_together = ('transaction_id', 'source_row_number')
        #   indexes = [
        #       models.Index(fields=['transaction_id']),
        #       models.Index(fields=['client_id']),
        #       models.Index(fields=['stock_code']),
        #   ]




class SourceRowWithIssue(models.Model):
    source_file = models.CharField(max_length=255)
    row_number = models.PositiveIntegerField()
    raw_row = models.JSONField()

    class Meta:
        db_table = "source_rows_with_issues"
        constraints = [
            models.UniqueConstraint(
                fields=["source_file", "row_number"], name="uniq_source_row"
            )
        ]
        
class DataQualityIssue(models.Model):
      source_row = models.ForeignKey(SourceRowWithIssue, on_delete=models.CASCADE, related_name='issues')
      transaction_id = models.CharField(max_length=100, blank=True)
      column_name = models.CharField(max_length=100, null=True, blank=True)
      issue_type = models.CharField(max_length=30, choices=IssueType.choices)
      message = models.TextField()
      action = models.CharField(max_length=20, choices=Action.choices)
      related_row_numbers = ArrayField(models.PositiveIntegerField(), blank=True, default=list)

      class Meta:
          db_table = 'data_quality_issues'
        #   indexes = [
        #       models.Index(fields=['transaction_id'])
        #   ]



