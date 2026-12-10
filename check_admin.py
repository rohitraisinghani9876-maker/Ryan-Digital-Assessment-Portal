
import getpass
import mysql.connector

from werkzeug.security import check_password_hash
from config import Config

username = input("Admin username: ").strip()
password = getpass.getpass("Admin password: ")

conn = mysql.connector.connect(
    host=Config.DB_HOST,
    port=Config.DB_PORT,
    user=Config.DB_USER,
    password=Config.DB_PASSWORD,
    database=Config.DB_NAME
)

cursor = conn.cursor(dictionary=True)

cursor.execute(
    "SELECT username, password_hash FROM admins WHERE username = %s",
    (username,)
)

admin = cursor.fetchone()

if not admin:
    print("RESULT: Username not found")
else:
    print("RESULT: Username found")
    print("PASSWORD CHECK:",
          check_password_hash(admin["password_hash"], password))

cursor.close()
conn.close()
