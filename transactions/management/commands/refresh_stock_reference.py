import csv
import re
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from transactions.nse_reference import NSEReferenceClient


def normalize_company_name(name):
    normalized = re.sub(r"[^\w&]+", " ", name.casefold())
    normalized = re.sub(r"\b(ltd|limited)\b", "", normalized)
    return " ".join(normalized.split())


class Command(BaseCommand):
    help = "Refresh NSE company names in reference/stock_master.csv"

    def add_arguments(self, parser):
        parser.add_argument(
            "--symbols",
            nargs="+",
            help="Stock symbols to refresh; defaults to every reference symbol.",
        )

    def handle(self, *args, **options):
        reference_file = Path(settings.BASE_DIR) / "reference" / "stock_master.csv"
        with reference_file.open(newline="", encoding="utf-8") as file:
            reader = csv.DictReader(file)
            rows = list(reader)
            fieldnames = reader.fieldnames
            if "nse_name" not in (fieldnames or []):
                raise CommandError(
                    "reference/stock_master.csv must contain an nse_name column."
                )

        symbols = {
            symbol.strip().upper()
            for symbol in (options["symbols"] or [row["stock_code"] for row in rows])
        }
        known_symbols = {row["stock_code"].strip().upper() for row in rows}
        unknown_symbols = symbols - known_symbols
        if unknown_symbols:
            raise CommandError(
                f"Unknown stock symbols: {', '.join(sorted(unknown_symbols))}"
            )

        client = NSEReferenceClient()
        try:
            for row in rows:
                symbol = row["stock_code"].strip().upper()
                if symbol in symbols:
                    nse_name = client.get_company_name(symbol)
                    if normalize_company_name(row["stock_name"]) != normalize_company_name(
                        nse_name
                    ):
                        raise CommandError(
                            f"{symbol} reference name "
                            f'"{row["stock_name"]}" does not match NSE name '
                            f'"{nse_name}".'
                        )
                    row["nse_name"] = nse_name
        except (OSError, ValueError) as error:
            raise CommandError(f"NSE reference refresh failed: {error}") from error

        temporary_file = reference_file.with_suffix(".tmp")
        with temporary_file.open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
        temporary_file.replace(reference_file)

        self.stdout.write(
            self.style.SUCCESS(f"Refreshed {len(symbols)} NSE stock references.")
        )
