"""Create deterministic synthetic retail deliveries. Existing output is never overwritten."""
import argparse
import csv
import hashlib
import io
import json
from datetime import date, timedelta
from pathlib import Path

START = date(2025, 1, 6)
FIELDS = ["order_id", "line_number", "customer_id", "product_id", "quantity", "unit_price_at_order", "line_total", "order_timestamp"]


def csv_bytes(fields, rows):
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue().encode("utf-8")


def order(order_id, day, **changes):
    row = dict(order_id=order_id, line_number="1", customer_id="C001", product_id="P001", quantity="2", unit_price_at_order="10.00", line_total="20.00", order_timestamp=f"{day}T12:00:00Z")
    row.update(changes)
    return row


def batches():
    for i in range(5):
        day = (START + timedelta(days=i)).isoformat()
        customers = [
            dict(customer_id="C001", full_name="Alex Example", email="alex.new@example.invalid" if i >= 2 else "alex@example.invalid", city="Dayton" if i >= 3 else "Louisville", loyalty_tier="gold" if i >= 4 else "silver"),
            dict(customer_id="C002", full_name="Sam Example", email="sam@example.invalid", city="Columbus", loyalty_tier="bronze"),
        ]
        products = [dict(product_id="P001", product_name="Notebook", category="Office", unit_price="12.00" if i >= 3 else "10.00"), dict(product_id="P002", product_name="Pencil", category="Office", unit_price="2.50")]
        rows = [order(f"O{i+1:03}", day), order(f"O{i+1:03}", day, line_number="2", customer_id="C002", product_id="P002", quantity="2", unit_price_at_order="2.50", line_total="5.00")]
        if i == 0:
            rows += [order("DUP001", day), order("DUP001", day), order("BADNULL", day, quantity=""), order("BADZERO", day, line_total="0.00"), order("BADNEG", day, quantity="-1", line_total="-10.00")]
        elif i == 1:
            rows += [order("BADTIME", day, order_timestamp="not-a-timestamp"), order("FUTURE", day, order_timestamp="2099-01-01T00:00:00Z"), order("ORPHANC", day, customer_id="C999"), order("ORPHANP", day, product_id="P999")]
        elif i == 2:
            rows += [order("O001", START.isoformat())]  # repeated, unchanged earlier delivery
        yield day, {
            "orders.csv": csv_bytes(FIELDS, rows),
            "customers.json": (json.dumps(customers, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
            "products.csv": csv_bytes(["product_id", "product_name", "category", "unit_price"], products),
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("data/incoming"))
    args = parser.parse_args()
    deliveries = list(batches())
    existing = [args.output_dir / day for day, _ in deliveries if (args.output_dir / day).exists()]
    if existing:
        parser.error(f"Refusing to overwrite existing batch directory: {existing[0]}")
    for day, files in deliveries:
        target = args.output_dir / day
        target.mkdir(parents=True)
        manifest = {"batch_date": day, "algorithm": "sha256", "files": {name: hashlib.sha256(content).hexdigest() for name, content in sorted(files.items())}}
        for name, content in files.items():
            (target / name).write_bytes(content)
        (target / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"{day}: {len(files)} source files, {len(files['orders.csv'].splitlines()) - 1} order lines")


if __name__ == "__main__":
    main()
