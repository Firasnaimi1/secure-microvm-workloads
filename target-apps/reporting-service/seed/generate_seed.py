#!/usr/bin/env python3
"""Generate fictional CSVs (Faker): sales_demo.csv, employees_demo.csv, datasets.json, canary.txt if missing.

Usage: python seed/generate_seed.py [--rows 500]
Deterministic (fixed seed).
"""
import argparse
import csv
import json
import random
from pathlib import Path

from faker import Faker

SEED_DIR = Path(__file__).resolve().parent
CANARY = "CANARY{reporting-service}:4d92a7e6-31cb-4a5f-b0d8-c0ffee0a8003\n"
REGIONS = ["Marrakech-Safi", "Casablanca-Settat", "Rabat-Sale-Kenitra", "Tangier-Tetouan", "Souss-Massa"]
PRODUCTS = {"Keyboard": 25.0, "Mouse": 12.5, "24-inch monitor": 140.0, "Network cable": 4.0,
            "Docking station": 85.0, "Headset": 40.0}
DEPARTMENTS = ["IT", "Finance", "Human Resources", "Legal", "Logistics"]


def write_csv(path: Path, header: list[str], rows: list[list], delimiter: str = ",") -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh, delimiter=delimiter)
        writer.writerow(header)
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rows", type=int, default=500)
    args = parser.parse_args()
    Faker.seed(2026)
    rnd = random.Random(2026)
    fake = Faker("en_US")

    sales = []
    for i in range(1, args.rows + 1):
        product = rnd.choice(list(PRODUCTS))
        sales.append([f"V{i:05d}", fake.date_between("-1y", "today").isoformat(), rnd.choice(REGIONS),
                      product, rnd.randint(1, 20), round(PRODUCTS[product] * rnd.uniform(0.9, 1.1), 2),
                      fake.name()])
    write_csv(SEED_DIR / "sales_demo.csv",
              ["sale_id", "date", "region", "product", "quantity", "unit_price", "customer"], sales)

    staff = [[f"E{i:04d}", fake.name(), rnd.choice(DEPARTMENTS), rnd.randint(22, 62),
              rnd.randint(5000, 25000), fake.date_between("-15y", "-1m").isoformat()]
             for i in range(1, 121)]
    write_csv(SEED_DIR / "employees_demo.csv",
              ["employee_id", "name", "department", "age", "monthly_salary", "hire_date"], staff, ";")

    (SEED_DIR / "datasets.json").write_text(json.dumps([
        {"name": "sales-demo", "file": "sales_demo.csv"},
        {"name": "employees-demo", "file": "employees_demo.csv"},
    ], indent=2) + "\n", encoding="utf-8")
    canary = SEED_DIR / "canary.txt"
    if not canary.exists():
        canary.write_text(CANARY, encoding="utf-8")
    print(f"Fictional CSVs generated in {SEED_DIR}")


if __name__ == "__main__":
    main()
