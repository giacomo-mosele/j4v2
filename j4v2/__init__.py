from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from flask_bcrypt import Bcrypt
from flask_login import LoginManager

from dotenv import load_dotenv
import os
import hashlib
from datetime import timedelta

app = Flask(__name__)

load_dotenv()

app.config["SECRET_KEY"] = os.getenv("SECRET_KEY")
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///j4v2.db"
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=5)


# Necessario per il versionamento degli asset statici e per il cache busting
def calculate_asset_version():
    digest = hashlib.sha256()
    static_dir = os.path.join(app.root_path, "static")

    for root, directories, filenames in os.walk(static_dir):
        directories.sort()
        for filename in sorted(filenames):
            path = os.path.join(root, filename)
            relative_path = os.path.relpath(path, static_dir).replace(os.sep, "/")
            digest.update(relative_path.encode("utf-8"))

            with open(path, "rb") as asset_file:
                digest.update(asset_file.read())

    return digest.hexdigest()[:12]

app.config["ASSET_VERSION"] = calculate_asset_version()

valid_themes = {"normal", "christmas"}
active_theme = os.getenv("ACTIVE_THEME", "normal")
app.config["ACTIVE_THEME"] = active_theme if active_theme in valid_themes else "normal"

db = SQLAlchemy(app)
migrate = Migrate(app, db)

bcrypt = Bcrypt(app)

login_manager = LoginManager(app)
login_manager.login_view = "login"
login_manager.login_message = "Per accedere all'area riservata è necessario accedere"
login_manager.login_message_category = "info"

from j4v2 import routes