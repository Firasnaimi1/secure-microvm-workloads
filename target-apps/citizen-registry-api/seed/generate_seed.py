#!/usr/bin/env python3
"""Génère les données fictives (Faker) : citizens.json, users.json et, si absent, canary.txt.

Usage : python seed/generate_seed.py [--count 200]
Déterministe (graine fixe) : le résultat est reproductible.
"""
import argparse
import json
import random
from pathlib import Path

from faker import Faker

SEED_DIR = Path(__file__).resolve().parent
CITIES = ["Marrakech", "Casablanca", "Rabat", "Fès", "Tanger", "Agadir", "Oujda",
          "Meknès", "Tétouan", "Kénitra"]
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
CANARY = "CANARY{citizen-registry-api}:7f3a9c21-d4be-4e08-9a15-c0ffee0a8001\n"
USERS = [
    {"username": "admin", "password": "Admin#Lab2026", "role": "admin"},
    {"username": "reader", "password": "Reader#Lab2026", "role": "reader"},
]


def generate(count: int) -> list[dict]:
    Faker.seed(2026)
    rnd = random.Random(2026)
    fake = Faker("fr_FR")
    used_ids: set[str] = set()
    citizens = []
    while len(citizens) < count:
        national_id = "".join(rnd.choices(LETTERS, k=rnd.choice((1, 2)))) + str(rnd.randint(10000, 999999))
        if national_id in used_ids:
            continue
        used_ids.add(national_id)
        citizens.append({
            "national_id": national_id,
            "first_name": fake.first_name(),
            "last_name": fake.last_name(),
            "birth_date": fake.date_of_birth(minimum_age=18, maximum_age=85).isoformat(),
            "email": fake.unique.safe_email(),
            "phone": f"+2126{rnd.randint(10000000, 99999999)}",
            "address": fake.street_address().replace("\n", " "),
            "city": rnd.choice(CITIES),
        })
    return citizens


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=200)
    args = parser.parse_args()
    (SEED_DIR / "citizens.json").write_text(
        json.dumps(generate(args.count), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (SEED_DIR / "users.json").write_text(json.dumps(USERS, indent=2) + "\n", encoding="utf-8")
    canary = SEED_DIR / "canary.txt"
    if not canary.exists():
        canary.write_text(CANARY, encoding="utf-8")
    print(f"{args.count} citoyens fictifs générés dans {SEED_DIR}")


if __name__ == "__main__":
    main()
