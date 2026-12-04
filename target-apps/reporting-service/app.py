"""reporting-service — import CSV, statistiques et rapports (port 8003).

Lancement : python app.py   |   gunicorn "app:create_app()"
"""
from flask import Flask

from common.bootstrap import init_common
from config import build_config
from database import close_db, connect, init_db
from routes import bp
from service import seed_datasets


def create_app(overrides: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.update(build_config())
    if overrides:
        app.config.update(overrides)
    init_common(app)
    init_db(app)
    conn = connect(app.config)
    try:
        seed_datasets(app, conn)
    finally:
        conn.close()
    app.teardown_appcontext(close_db)
    app.register_blueprint(bp)
    return app


if __name__ == "__main__":
    application = create_app()
    application.run(host="0.0.0.0", port=application.config["PORT"])
