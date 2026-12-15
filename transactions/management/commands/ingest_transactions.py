from django.core.management.base import BaseCommand

from transactions.ingest_transactions.csv_ingestion import CSVFileIngestor


class Command(BaseCommand):
    help = "Ingest and validate client transactions from a CSV file"

    def add_arguments(self, parser):
        parser.add_argument("file_path")

    def handle(self, *args, **options):
        result = CSVFileIngestor(options["file_path"]).ingest()
        self.stdout.write(
            self.style.SUCCESS(
                f"Read {result['rows_read']} rows; "
                f"created {result['transactions_created']} transactions."
            )
        )
