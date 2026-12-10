import getpass
import mysql.connector
from werkzeug.security import generate_password_hash, check_password_hash
from config import Config

username = "RAYAN"

password = getpass.getpass("Enter your NEW password (minimum 12 characters): ")
confirm = getpass.getpass("Confirm your NEW password: ")

if password != confirm:
    raise SystemExit("ERROR: Passwords do not match.")

if len(password) < 12:
    raise SystemExit("ERROR: Password must be at least 12 characters.")

connection = mysql.connector.connect(
    host=Config.DB_HOST,
    port=Config.DB_PORT,
    user=Config.DB_USER,
    password=Config.DB_PASSWORD,
    database=Config.DB_NAME
)

cursor = connection.cursor()

cursor.execute(
    "UPDATE admins SET password_hash=%s WHERE username=%s",
    (generate_password_hash(password), username)
)

if cursor.rowcount != 1:
    connection.rollback()
    print("ERROR: Administrator account not found or not updated.")
else:
    connection.commit()

    cursor.execute(
        "SELECT password_hash FROM admins WHERE username=%s",
        (username,)
    )

    saved_hash = cursor.fetchone()[0]

    if check_password_hash(saved_hash, password):
        print("SUCCESS: Password updated and verified in MySQL!")
    else:
        print("ERROR: Password verification failed.")

cursor.close()
connection.close()
