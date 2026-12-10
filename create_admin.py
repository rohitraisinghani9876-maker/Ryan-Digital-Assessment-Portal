
import getpass
import mysql.connector

from werkzeug.security import generate_password_hash
from config import Config


connection = mysql.connector.connect(
    host=Config.DB_HOST,
    port=Config.DB_PORT,
    user=Config.DB_USER,
    password=Config.DB_PASSWORD,
    database=Config.DB_NAME
)

username = input("Enter Admin username: ").strip()
password = getpass.getpass("Enter Admin password: ")

if not username or len(password) < 10:
    raise SystemExit(
        "Username is required and password must be at least 10 characters."
    )

cursor = connection.cursor()

cursor.execute(
    "SELECT id FROM admins WHERE username = %s",
    (username,)
)

if cursor.fetchone():
    print("This Admin username already exists.")
else:
    cursor.execute(
        """
        INSERT INTO admins (username, password_hash)
        VALUES (%s, %s)
        """,
        (username, generate_password_hash(password))
    )

    connection.commit()
    print("Administrator account created successfully.")

cursor.close()
connection.close()
