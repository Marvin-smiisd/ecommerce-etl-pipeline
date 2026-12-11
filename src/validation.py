"""Pure record validation; no database or filesystem dependencies."""
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation

FIELDS = {
    "customers": {"customer_id", "full_name", "email", "city", "loyalty_tier"},
    "products": {"product_id", "product_name", "category", "unit_price"},
    "orders": {"order_id", "line_number", "customer_id", "product_id", "quantity", "unit_price_at_order", "line_total", "order_timestamp"},
}
REQUIRED = {
    "customers": {"customer_id", "full_name"},
    "products": {"product_id", "product_name", "unit_price"},
    "orders": FIELDS["orders"],
}


def key(kind, row):
    def text(value):
        return "" if value is None else str(value).strip()
    if kind == "orders":
        line = text(row.get("line_number"))
        if line.isascii() and line.isdigit():
            line = str(int(line))
        return (text(row.get("order_id")), line)
    return (text(row.get(kind[:-1] + "_id")),)


def validate(records, batch_date):
    """Return findings keyed by (source type, one-based record position)."""
    findings = {}

    def add(kind, pos, code, reason):
        findings.setdefault((kind, pos), []).append((code, reason))

    for kind, rows in records.items():
        counts = Counter(key(kind, row) for row in rows if isinstance(row, dict))
        for pos, row in enumerate(rows, 1):
            if not isinstance(row, dict):
                add(kind, pos, "invalid_record", "Record must be an object.")
                continue
            if set(row) != FIELDS[kind]:
                add(kind, pos, "schema", "Fields do not match the expected source schema.")
            for field, value in row.items():
                if value is not None and not isinstance(value, str):
                    add(kind, pos, "type_" + str(field), f"{field} must be text or null.")
            for field in sorted(REQUIRED[kind]):
                value = row.get(field)
                if value is None or not isinstance(value, (str, int, float)) or not str(value).strip():
                    add(kind, pos, "required_" + field, f"{field} is required.")
            # Ambiguous duplicates are all rejected, avoiding an arbitrary winner.
            if all(key(kind, row)) and counts[key(kind, row)] > 1:
                add(kind, pos, "duplicate_key", "Business key occurs more than once in this file.")
            numeric = ("unit_price",) if kind == "products" else (("unit_price_at_order", "line_total") if kind == "orders" else ())
            values = {}
            for field in numeric:
                try:
                    value = Decimal(str(row.get(field, "")))
                    if not value.is_finite() or value <= 0 or value.as_tuple().exponent < -2 or value > Decimal("9999999999.99"):
                        raise ValueError()
                    values[field] = value
                except (InvalidOperation, ValueError):
                    add(kind, pos, "invalid_" + field, f"{field} must be a positive amount with at most two decimals.")
            if kind == "orders":
                for field in ("line_number", "quantity"):
                    raw = str(row.get(field, ""))
                    if not raw.isascii() or not raw.isdigit() or not 0 < int(raw) <= 2147483647:
                        add(kind, pos, "invalid_" + field, f"{field} must be a positive 32-bit integer.")
                    else:
                        values[field] = int(raw)
                if all(x in values for x in ("quantity", "unit_price_at_order", "line_total")) and values["quantity"] * values["unit_price_at_order"] != values["line_total"]:
                    add(kind, pos, "line_total_mismatch", "Line total must equal quantity times order-time price.")
                try:
                    ts = datetime.fromisoformat(str(row.get("order_timestamp", "")).replace("Z", "+00:00"))
                    if ts.tzinfo is None or ts.utcoffset() is None:
                        raise ValueError()
                    if ts.astimezone(timezone.utc) >= datetime.combine(batch_date + timedelta(days=1), time.min, timezone.utc):
                        add(kind, pos, "future_timestamp", "Order timestamp must precede the end of the batch date in UTC.")
                except (ValueError, OverflowError):
                    add(kind, pos, "invalid_timestamp", "Order timestamp must be ISO 8601 with a timezone.")

    # A reference is usable only when its source dimension record passed validation.
    valid_ids = {}
    for kind in ("customers", "products"):
        valid_ids[kind] = {key(kind, row)[0] for pos, row in enumerate(records[kind], 1) if isinstance(row, dict) and (kind, pos) not in findings}
    for pos, row in enumerate(records["orders"], 1):
        if not isinstance(row, dict):
            continue
        for kind in ("customers", "products"):
            field = kind[:-1] + "_id"
            value = row.get(field)
            if value is not None and str(value).strip() and str(value).strip() not in valid_ids[kind]:
                add("orders", pos, "missing_" + field, f"No valid {kind[:-1]} in this batch matches {field}.")
    return findings
