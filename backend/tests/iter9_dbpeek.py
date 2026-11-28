# Helper (not a test): peek at payment/review related collections for iteration 9 planning
import sys

sys.path.insert(0, "/app/backend")
from tests.test_iter6_razorpay_autopay import DB  # noqa: E402

for ident in ("tester@example.com", "+12015550142", "+919028489568"):
    u = DB.users.find_one({"$or": [{"email": ident}, {"mobile": ident}]}, {"_id": 0, "id": 1, "name": 1, "role": 1})
    if not u:
        print("no user", ident); continue
    print(ident, u, "orders PAID:", DB.orders.count_documents({"user_id": u["id"], "status": "PAID"}),
          "autopay logs:", DB.payments_log.count_documents({"user_id": u["id"], "kind": "autopay"}),
          "bookings completed:", DB.bookings.count_documents({"user_id": u["id"], "status": "completed"}),
          "memberships active:", DB.memberships.count_documents({"user_id": u["id"], "status": "active"}))
print("reviews", DB.reviews.count_documents({}), list(DB.reviews.find({}, {"_id": 0, "id": 1, "status": 1, "service_id": 1, "rating": 1}))[:5])
print("invoices", DB.invoices.count_documents({}), list(DB.counters.find({}, {"_id": 0})))
print("sample order", DB.orders.find_one({"status": "PAID"}, {"_id": 0}))
print("sample paylog", DB.payments_log.find_one({"kind": "autopay"}, {"_id": 0}))
print("settings keys", [k for k in (DB.settings.find_one({}, {"_id": 0}) or {}).keys()])
