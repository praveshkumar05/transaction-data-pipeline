from django.core.management.base import BaseCommand

from transactions.ingestion.csv_ingestor import CSVFileIngestor


class Command(BaseCommand):
    help = "Ingest and validate client transactions from a CSV file"

    def add_arguments(self, parser):
        parser.add_argument("file_path")
        parser.add_argument(
            "--source-key",
            default=CSVFileIngestor.DEFAULT_SOURCE_KEY,
            help="Stable identity of the feed being ingested.",
        )

    def handle(self, *args, **options):
        result = CSVFileIngestor(
            options["file_path"],
            source_key=options["source_key"],
        ).ingest()
        if result["idempotent"]:
            self.stdout.write(
                self.style.SUCCESS(
                    f"Run {result['run_id']} already processed this content; "
                    "no changes made."
                )
            )
            return

        self.stdout.write(
            self.style.SUCCESS(
                f"Run {result['run_id']} completed: "
                f"read {result['rows_read']} rows, "
                f"accepted {result['rows_accepted']}, "
                f"quarantined {result['rows_quarantined']}, "
                f"created {result['transactions_created']} transactions, "
                f"updated {result['transactions_updated']}."
            )
        )
