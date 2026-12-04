"""Préparation du dossier /data et installation du canari."""
import json
import shutil
from pathlib import Path


def prepare_data_dir(app) -> None:
    data_dir = Path(app.config["DATA_DIR"])
    data_dir.mkdir(parents=True, exist_ok=True)
    canary_src = Path(app.config["SEED_DIR"]) / "canary.txt"
    if canary_src.is_file():
        # Toujours réécrit : le contenu du canari reste celui de seed/canary.txt.
        shutil.copyfile(canary_src, data_dir / "canary.txt")
    else:
        app.logger.warning("seed/canary.txt introuvable : %s", canary_src)


def load_json(path: Path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)
