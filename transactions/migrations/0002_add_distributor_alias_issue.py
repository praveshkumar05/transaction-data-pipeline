from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("transactions", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="dataqualityissue",
            name="issue_type",
            field=models.CharField(
                choices=[
                    ("duplicate_id", "Duplicate Id"),
                    ("duplicate_id_mismatch", "Duplicate Id With Mismatch"),
                    ("invalid_date", "Invalid Date"),
                    ("ambiguous_date", "Ambiguous Date"),
                    ("invalid_number", "Invalid Number"),
                    ("missing_value", "Missing Value"),
                    ("invalid_value", "Invalid Value"),
                    ("value_mismatch", "Value Mismatch"),
                    ("code_name_mismatch", "Code Name Mismatch"),
                    ("unknown_distributor", "Unknown Distributor"),
                    ("unknown_fund_type", "Unknown Fund Type"),
                    ("unknown_transaction_type", "Unknown Transaction Type"),
                    ("unknown_stock_code", "Unknown Stock Code"),
                    ("distributor_alias", "Distributor Alias"),
                ],
                max_length=30,
            ),
        ),
    ]
