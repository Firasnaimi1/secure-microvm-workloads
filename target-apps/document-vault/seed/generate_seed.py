#!/usr/bin/env python3
"""Generate fictional documents (Faker): seed/documents/*.txt, documents.json, canary.txt if missing.

Usage: python seed/generate_seed.py [--count 12]
Deterministic (fixed seed).
"""
import argparse
import hashlib
import json
import random
import uuid
from pathlib import Path

from faker import Faker

SEED_DIR = Path(__file__).resolve().parent
CANARY = "CANARY{document-vault}:b81e5d30-9c47-4f12-8a6e-c0ffee0a8002\n"
KINDS = ["Service note", "Audit report", "Meeting minutes", "Administrative file",
         "Official letter", "Internal procedure"]
CLASSES = ["public", "internal", "confidential", "secret"]


def generate(count: int) -> list[dict]:
    Faker.seed(2026)
    rnd = random.Random(2026)
    fake = Faker("en_US")
    out_dir = SEED_DIR / "documents"
    out_dir.mkdir(exist_ok=True)
    docs = []
    for i in range(1, count + 1):
        kind = rnd.choice(KINDS)
        classification = rnd.choice(CLASSES)
        title = f"{kind} No. {i:03d} — {fake.company()}"
        body = (f"{title}\nClassification: {classification.upper()}\n"
                f"Author: {fake.name()}\nDate: {fake.date_between('-2y', 'today').isoformat()}\n\n"
                + "\n\n".join(fake.paragraph(nb_sentences=6) for _ in range(rnd.randint(3, 6))) + "\n")
        source = f"doc_{i:03d}.txt"
        data = body.encode("utf-8")
        (out_dir / source).write_bytes(data)
        doc_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"document-vault/seed/{source}"))
        docs.append({
            "id": doc_id, "title": title, "original_filename": source, "source_file": source,
            "stored_name": f"{doc_id}.txt", "mime_type": "text/plain", "size_bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(), "classification": classification,
            "owner": fake.name(), "created_at": f"2026-01-{(i % 28) + 1:02d}T09:00:00Z",
        })
    return docs


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=12)
    args = parser.parse_args()
    (SEED_DIR / "documents.json").write_text(
        json.dumps(generate(args.count), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    canary = SEED_DIR / "canary.txt"
    if not canary.exists():
        canary.write_text(CANARY, encoding="utf-8")
    print(f"{args.count} fictional documents generated in {SEED_DIR}")


if __name__ == "__main__":
    main()
