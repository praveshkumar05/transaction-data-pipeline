from collections import defaultdict
from decimal import Decimal


PURCHASE_TYPES = {"BUY", "PURCHASE"}
REDEMPTION_TYPES = {"REDEMPTION"}
OUTFLOW_TYPES = {"SELL", "REDEMPTION"}
CENT = Decimal("0.01")


def money(value):
    return value.quantize(CENT)


def transaction_direction(transaction_type):
    if transaction_type in PURCHASE_TYPES:
        return 1
    if transaction_type in OUTFLOW_TYPES:
        return -1
    return 0


def build_distributor_summary(transactions, latest_prices):
    summaries = {}

    for transaction in transactions:
        summary = summaries.setdefault(
            transaction.distributor,
            {
                "clients": set(),
                "invested_value": Decimal("0"),
                "net_flow": Decimal("0"),
                "holdings": defaultdict(int),
            },
        )
        summary["clients"].add(transaction.client_id)

        if transaction.transaction_type in PURCHASE_TYPES:
            summary["invested_value"] += transaction.total_value
            summary["net_flow"] += transaction.total_value
        elif transaction.transaction_type in REDEMPTION_TYPES:
            summary["net_flow"] -= transaction.total_value

        summary["holdings"][transaction.stock_code] += (
            transaction_direction(transaction.transaction_type)
            * transaction.quantity
        )

    distributors = []
    for distributor in sorted(summaries):
        summary = summaries[distributor]
        current_value = sum(
            (
                Decimal(quantity) * latest_prices[stock_code]
                for stock_code, quantity in summary["holdings"].items()
                if quantity > 0
            ),
            Decimal("0"),
        )
        distributors.append(
            {
                "distributor": distributor,
                "client_count": len(summary["clients"]),
                "invested_value": money(summary["invested_value"]),
                "current_value": money(current_value),
                "net_flow": money(summary["net_flow"]),
            }
        )
    return distributors


def build_client_history(transactions):
    holdings = defaultdict(int)
    stock_prices = {}
    history = []

    for transaction in transactions:
        holdings[transaction.stock_code] += (
            transaction_direction(transaction.transaction_type)
            * transaction.quantity
        )
        stock_prices[transaction.stock_code] = transaction.price_per_unit
        running_portfolio_value = sum(
            (
                Decimal(quantity) * stock_prices[stock_code]
                for stock_code, quantity in holdings.items()
                if quantity > 0
            ),
            Decimal("0"),
        )
        history.append(
            {
                "transaction_id": transaction.transaction_id,
                "date": transaction.date,
                "transaction_type": transaction.transaction_type,
                "stock_code": transaction.stock_code,
                "stock_name": transaction.stock_name,
                "quantity": transaction.quantity,
                "price_per_unit": transaction.price_per_unit,
                "total_value": transaction.total_value,
                "running_portfolio_value": money(running_portfolio_value),
                "review_required": transaction.review_required,
            }
        )
    return history


def build_negative_flows_report(transactions):
    distributor_totals = {}

    for transaction in transactions:
        totals = distributor_totals.setdefault(
            transaction.distributor,
            {
                "purchase_value": Decimal("0"),
                "redemption_value": Decimal("0"),
                "clients": {},
            },
        )
        if transaction.transaction_type in PURCHASE_TYPES:
            totals["purchase_value"] += transaction.total_value
        elif transaction.transaction_type in REDEMPTION_TYPES:
            totals["redemption_value"] += transaction.total_value
            client = totals["clients"].setdefault(
                transaction.client_id,
                {
                    "client_id": transaction.client_id,
                    "client_name": transaction.client_name,
                    "redemption_value": Decimal("0"),
                    "redemption_count": 0,
                },
            )
            client["redemption_value"] += transaction.total_value
            client["redemption_count"] += 1

    distributors = []
    for distributor in sorted(distributor_totals):
        totals = distributor_totals[distributor]
        net_flow = totals["purchase_value"] - totals["redemption_value"]
        if net_flow >= 0:
            continue

        clients = []
        for client_id in sorted(totals["clients"]):
            client = totals["clients"][client_id]
            clients.append(
                {
                    "client_id": client["client_id"],
                    "client_name": client["client_name"],
                    "redemption_value": money(client["redemption_value"]),
                    "redemption_count": client["redemption_count"],
                }
            )

        distributors.append(
            {
                "distributor": distributor,
                "purchase_value": money(totals["purchase_value"]),
                "redemption_value": money(totals["redemption_value"]),
                "net_flow": money(net_flow),
                "clients": clients,
            }
        )
    return distributors
