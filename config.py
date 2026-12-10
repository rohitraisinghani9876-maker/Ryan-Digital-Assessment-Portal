
import os
from dotenv import load_dotenv

load_dotenv()

class Config:

    SECRET_KEY = os.getenv(
        "FLASK_SECRET_KEY",
        "development-secret-change-before-deployment"
    )

    # Railway MySQL variables take priority.
    # Local DB_* variables remain available for XAMPP.

    DB_HOST = (
        os.getenv("MYSQLHOST")
        or os.getenv("DB_HOST")
        or "127.0.0.1"
    )

    DB_PORT = int(
        os.getenv("MYSQLPORT")
        or os.getenv("DB_PORT")
        or "3306"
    )

    DB_NAME = (
        os.getenv("MYSQLDATABASE")
        or os.getenv("DB_NAME")
        or "ryan_assessment_demo_db"
    )

    DB_USER = (
        os.getenv("MYSQLUSER")
        or os.getenv("DB_USER")
        or "root"
    )

    DB_PASSWORD = (
        os.getenv("MYSQLPASSWORD")
        or os.getenv("DB_PASSWORD")
        or ""
    )
