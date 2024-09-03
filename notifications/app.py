import logging

from flask import Flask

from notifications import errors
from notifications.api import BLUEPRINTS
from notifications.api.common import close_connection
from notifications.config import Config


def create_app(config=None):
    config = config or Config()

    app = Flask("notifications")
    app.config["SETTINGS"] = config
    app.config["JWT_SECRET"] = config.jwt_secret
    app.json.sort_keys = False
    app.url_map.strict_slashes = False

    logging.basicConfig(level=config.log_level,
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")
    if not config.jwt_secret:
        app.logger.warning("JWT_SECRET is empty, every request will be rejected")

    for blueprint in BLUEPRINTS:
        app.register_blueprint(blueprint)
    errors.register(app)
    app.teardown_appcontext(close_connection)
    return app


app = create_app()
