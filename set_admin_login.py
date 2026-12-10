import mysql.connector
from werkzeug.security import generate_password_hash, check_password_hash
from config import Config

username = "RAYAN"
password = "Rayan@123456789"

conn = mysql.connector.connect(
    host=Config.DB_HOST,
    port=Config.DB_PORT,
    user=Config.DB_USER,
    password=Config.DB_PASSWORD,
    database=Config.DB_NAME
)

cursor = conn.cursor()
cursor.execute(
    "SELECT id FROM admins WHERE username = %s",
    (username,)
)
admin = cursor.fetchone()

if not admin:
    print("ERROR: RAYAN administrator not found.")
else:
    hashed = generate_password_hash(password)
    cursor.execute(
        "UPDATE admins SET password_hash = %s WHERE id = %s",
        (hashed, admin[0])
    )
    conn.commit()

    cursor.execute(
        "SELECT password_hash FROM admins WHERE id = %s",
        (admin[0],)
    )
    saved_hash = cursor.fetchone()[0]

    if check_password_hash(saved_hash, password):
        print("SUCCESS: Username and password verified!")
        print("USERNAME: RAYAN")
    else:
        print("ERROR: Password verification failed.")

cursor.close()
conn.close()
