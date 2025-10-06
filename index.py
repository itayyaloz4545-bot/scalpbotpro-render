from pymongo import MongoClient
from urllib.parse import quote_plus

DB_USER = "itayyaloz4545"  # שם משתמש מ-Atlas
DB_PASS = "itayyaloz55"    # הסיסמה שלך
DB_NAME = "ScalpBot"       # שם הדאטאבייס
HOST    = "scalpbotpro.4lqia7q.mongodb.net"  # הכתובת שלך ב-Atlas

MONGO_URI = (
    f"mongodb+srv://{DB_USER}:{quote_plus(DB_PASS)}@{HOST}/{DB_NAME}"
    f"?retryWrites=true&w=majority"
)

client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=30000)
db = client[DB_NAME]

try:
    users_collection = db["users"]
    if "users" not in db.list_collection_names() and "Users" in db.list_collection_names():
        users_collection = db["Users"]
except Exception:
    users_collection = db.get_collection("users")

profits_collection = db["profits"]