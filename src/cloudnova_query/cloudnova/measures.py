"""Business measures as named DuckDB views and table macros (spec F3).

Anything with money in another currency is a table macro, so that other
conversion rates can be stated in a query and are visible there:

    SELECT sum(amount_usd) FROM recognized_revenue(eur_rate := 1.10)

Everything else is a view.
"""

from decimal import Decimal

import duckdb

# Local amount = USD amount x rate, so USD = local amount / rate. This differs
# from the written briefing on purpose; see the README.
EUR_RATE = Decimal("1.08")
GBP_RATE = Decimal("1.27")

LIST_PRICES = {"Starter": 49, "Pro": 99, "Enterprise": 299}

_RATES = f"eur_rate := {EUR_RATE}, gbp_rate := {GBP_RATE}"
_LATEST_FIRST = "invoice_date DESC NULLS LAST, invoice_id DESC"
_ONE_ACCOUNT = "PARTITION BY customer_name, account_id"

_PRICES = ", ".join(f"('{plan}', {price})" for plan, price in LIST_PRICES.items())

DEFINITIONS = (
    f"""
    CREATE TABLE list_prices AS
    SELECT * FROM (VALUES {_PRICES}) AS prices(plan, price_usd_per_seat_month)
    """,
    # Every invoice, with its amount in USD.
    f"""
    CREATE MACRO invoices_usd({_RATES}) AS TABLE
    SELECT *,
           CAST(CASE currency
                    WHEN 'USD' THEN amount
                    WHEN 'EUR' THEN amount / eur_rate
                    WHEN 'GBP' THEN amount / gbp_rate
                END AS DECIMAL(18, 6)) AS amount_usd,
           invoice_date > current_date AS is_future_dated
    FROM invoices
    """,
    # Paid invoices and refunds. Refund amounts are negative, so a sum nets them.
    f"""
    CREATE MACRO recognized_revenue({_RATES}) AS TABLE
    SELECT * FROM invoices_usd(eur_rate := eur_rate, gbp_rate := gbp_rate)
    WHERE status IN ('paid', 'refunded')
    """,
    f"""
    CREATE MACRO refunds({_RATES}) AS TABLE
    SELECT *, -amount_usd AS refunded_usd
    FROM invoices_usd(eur_rate := eur_rate, gbp_rate := gbp_rate)
    WHERE status = 'refunded'
    """,
    f"""
    CREATE MACRO pending_and_failed({_RATES}) AS TABLE
    SELECT *, amount_usd AS exposed_usd
    FROM invoices_usd(eur_rate := eur_rate, gbp_rate := gbp_rate)
    WHERE status IN ('pending', 'failed')
    """,
    # One row per customer account, as of its latest invoice of any status.
    f"""
    CREATE VIEW accounts AS
    SELECT customer_name, account_id, plan, region, industry, churned,
           invoice_id AS latest_invoice_id, invoice_date AS latest_invoice_date,
           is_future_dated
    FROM invoices_usd()
    QUALIFY row_number() OVER ({_ONE_ACCOUNT} ORDER BY {_LATEST_FIRST}) = 1
    """,
    # The latest paid invoice of each account that isn't churned.
    f"""
    CREATE VIEW active_subscriptions AS
    WITH latest_paid AS (
        SELECT * FROM invoices_usd()
        WHERE status = 'paid'
        QUALIFY row_number() OVER ({_ONE_ACCOUNT} ORDER BY {_LATEST_FIRST}) = 1
    )
    SELECT paid.customer_name, paid.account_id, paid.plan, paid.region, paid.industry,
           paid.seats, paid.discount_pct, paid.invoice_id, paid.invoice_date,
           paid.is_future_dated, paid.status_conflict,
           CAST(price.price_usd_per_seat_month * paid.seats
                * (100 - paid.discount_pct) / 100.0 AS DECIMAL(18, 2)) AS mrr_usd
    FROM latest_paid AS paid
    JOIN accounts AS account
      ON account.customer_name = paid.customer_name
     AND account.account_id = paid.account_id
    JOIN list_prices AS price ON price.plan = paid.plan
    WHERE account.churned IS NOT TRUE
    """,
    # The score on each customer's latest invoice that has one.
    f"""
    CREATE VIEW customer_csat AS
    SELECT customer_name, csat_score, invoice_id, invoice_date
    FROM invoices
    WHERE csat_score IS NOT NULL
    QUALIFY row_number() OVER (PARTITION BY customer_name ORDER BY {_LATEST_FIRST}) = 1
    """,
    # "Top accounts" and "top customers" rank customers by name, not account IDs.
    f"""
    CREATE MACRO customer_revenue({_RATES}) AS TABLE
    SELECT revenue.customer_name,
           sum(revenue.amount_usd) AS revenue_usd,
           count(*) AS invoice_count,
           any_value(csat.csat_score) AS csat_score,
           count(*) FILTER (WHERE revenue.status_conflict) AS disputed_count,
           count(*) FILTER (WHERE revenue.is_future_dated) AS future_dated_count
    FROM recognized_revenue(eur_rate := eur_rate, gbp_rate := gbp_rate) AS revenue
    LEFT JOIN customer_csat AS csat USING (customer_name)
    GROUP BY revenue.customer_name
    """,
)


def define_measures(connection: duckdb.DuckDBPyConnection) -> None:
    """Add the views and macros to a database that has the `invoices` table."""
    for statement in DEFINITIONS:
        connection.execute(statement)
