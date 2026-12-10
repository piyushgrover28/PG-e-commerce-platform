import sqlite3, re, time, random
from typing import List, Optional
from fastapi import FastAPI, HTTPException, Header
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel

DB = "pg2.db"
app = FastAPI(title="PG")
PACK, RIDE_START, RIDE_END = 15, 45, 135   # seconds (demo speed: ~2 min delivery)

def db():
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row; return c

def init():
    c = db()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY, name TEXT, category TEXT, price REAL, emoji TEXT);
    CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, phone TEXT, address TEXT, total REAL,
        status TEXT DEFAULT 'Placed', created TEXT DEFAULT CURRENT_TIMESTAMP, created_ts REAL, lat REAL, lng REAL,
        store_lat REAL, store_lng REAL, agent_name TEXT, agent_phone TEXT, payment TEXT);
    CREATE TABLE IF NOT EXISTS order_items(id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER, product_id INTEGER, qty INTEGER, price REAL);
    CREATE TABLE IF NOT EXISTS tickets(id INTEGER PRIMARY KEY AUTOINCREMENT, type TEXT, order_id INTEGER, message TEXT, status TEXT DEFAULT 'Open', created TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS chat_log(id INTEGER PRIMARY KEY AUTOINCREMENT, session TEXT, sender TEXT, message TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
    """)
    cols = [r[1] for r in c.execute("PRAGMA table_info(products)")]
    if "stock" not in cols: c.execute("ALTER TABLE products ADD COLUMN stock INTEGER DEFAULT 25")
    if "active" not in cols: c.execute("ALTER TABLE products ADD COLUMN active INTEGER DEFAULT 1")
    if c.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 0:
        items = [
         ("Milk 500ml","Dairy",30,"🥛"),("Curd 400g","Dairy",35,"🥣"),("Paneer 200g","Dairy",85,"🧀"),("Eggs (6)","Dairy",54,"🥚"),("Butter 100g","Dairy",58,"🧈"),
         ("Bread","Bakery",40,"🍞"),("Banana (1kg)","Fruits",60,"🍌"),("Apple (1kg)","Fruits",180,"🍎"),("Grapes (500g)","Fruits",70,"🍇"),
         ("Tomato (1kg)","Vegetables",40,"🍅"),("Potato (1kg)","Vegetables",35,"🥔"),("Onion (1kg)","Vegetables",38,"🧅"),("Carrot (500g)","Vegetables",30,"🥕"),
         ("Chips","Snacks",20,"🍟"),("Biscuits","Snacks",25,"🍪"),("Chocolate","Snacks",50,"🍫"),("Noodles","Snacks",14,"🍜"),
         ("Cold Drink 750ml","Drinks",40,"🥤"),("Orange Juice 1L","Drinks",90,"🧃"),("Tea 250g","Drinks",120,"🍵"),("Coffee 100g","Drinks",190,"☕"),
         ("Rice (1kg)","Grocery",70,"🍚"),("Atta (5kg)","Grocery",260,"🌾"),("Cooking Oil 1L","Grocery",150,"🛢️"),("Sugar (1kg)","Grocery",48,"🧂"),("Dal (1kg)","Grocery",130,"🫘"),
         ("Paracetamol 500mg (10)","Medicines",25,"💊"),("ORS Sachet","Medicines",22,"🧪"),("Cough Syrup 100ml","Medicines",85,"🍯"),("Antacid Tablets","Medicines",30,"💊"),
         ("Band-Aid (10)","Medicines",35,"🩹"),("Vitamin C (15)","Medicines",60,"🍊"),("Digital Thermometer","Medicines",199,"🌡️"),("Hand Sanitizer","Medicines",55,"🧴"),
         ("Soap","Personal Care",38,"🧼"),("Shampoo","Personal Care",110,"🧴"),("Toothpaste","Personal Care",95,"🪥"),
         ("Detergent 1kg","Household",120,"🧺"),("Dish Wash","Household",99,"🍽️"),("Tissue Pack","Household",45,"🧻")]
        c.executemany("INSERT INTO products(name,category,price,emoji) VALUES(?,?,?,?)", items)
    c.commit(); c.close()
init()

class Item(BaseModel):
    id: int
    qty: int
class OrderReq(BaseModel):
    name: str; phone: str; address: str
    lat: float; lng: float
    payment: str = "Cash on Delivery"
    items: List[Item]
class ChatReq(BaseModel):
    session: str; message: str
    order_id: Optional[int] = None

@app.get("/api/products")
def products():
    c = db(); r = [dict(x) for x in c.execute("SELECT * FROM products WHERE active=1")]; c.close(); return r

@app.post("/api/orders")
def place_order(o: OrderReq):
    c = db(); total = 0; rows = []
    for i in o.items:
        p = c.execute("SELECT * FROM products WHERE id=?", (i.id,)).fetchone()
        if p and p["active"] and i.qty > 0:
            if p["stock"] < i.qty:
                c.close(); raise HTTPException(400, f"{p['name']}: only {p['stock']} left in stock")
            total += p["price"] * i.qty; rows.append((p["id"], i.qty, p["price"]))
            c.execute("UPDATE products SET stock=stock-? WHERE id=?", (i.qty, p["id"]))
    if not rows:
        c.close(); raise HTTPException(400, "Cart is empty or items are no longer available")
    agent = random.choice([("Rahul Kumar","9876501234"),("Amit Singh","9876505678"),("Sanjay Verma","9876509012")])
    cur = c.execute("""INSERT INTO orders(name,phone,address,total,created_ts,lat,lng,store_lat,store_lng,agent_name,agent_phone,payment)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""", (o.name,o.phone,o.address,total,time.time(),o.lat,o.lng,o.lat+0.012,o.lng+0.009,agent[0],agent[1],o.payment))
    oid = cur.lastrowid
    c.executemany("INSERT INTO order_items(order_id,product_id,qty,price) VALUES(?,?,?,?)", [(oid, *r) for r in rows])
    c.commit(); c.close()
    return {"order_id": oid, "total": total}

def track_info(oid):
    c = db(); o = c.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()
    if not o: c.close(); return None
    items = [dict(x) for x in c.execute("SELECT p.name,p.emoji,i.qty,i.price FROM order_items i JOIN products p ON p.id=i.product_id WHERE i.order_id=?", (oid,))]
    c.close()
    e = time.time() - o["created_ts"]
    if e < PACK: st, pr = "Order placed", 0
    elif e < RIDE_START: st, pr = "Packing your order", 0
    elif e < RIDE_END: st, pr = "Out for delivery", (e - RIDE_START) / (RIDE_END - RIDE_START)
    else: st, pr = "Delivered", 1
    d = dict(o); d.update(status=st, progress=pr, eta_seconds=max(0, int(RIDE_END - e)), items=items)
    return d

@app.get("/api/orders/{oid}/track")
def track(oid: int):
    return track_info(oid) or {"error": "not found"}

# ---------- Chatbot ----------
sessions = {}
def log(s, who, msg):
    c = db(); c.execute("INSERT INTO chat_log(session,sender,message) VALUES(?,?,?)", (s, who, msg)); c.commit(); c.close()
def make_ticket(t, oid, msg):
    c = db(); cur = c.execute("INSERT INTO tickets(type,order_id,message) VALUES(?,?,?)", (t, oid, msg)); c.commit(); tid = cur.lastrowid; c.close(); return tid
def detect(low):
    if any(w in low for w in ["refund","money back","return","cancel"]): return "refund"
    if any(w in low for w in ["track","where","status","eta","how long","agent","rider"]): return "track"
    if any(w in low for w in ["complain","late","damaged","missing","wrong","stale","rotten","bad","issue","problem","rude"]): return "complaint"
    if any(w in low for w in ["suggest","feature","idea","feedback","improve"]): return "suggestion"
    return None
def track_text(oid):
    t = track_info(oid)
    if not t: return None
    if t["status"] == "Delivered": return f"Order #{oid} has been delivered. Need a refund or have a complaint? Just tell me."
    return f"Order #{oid}: {t['status']}. Agent {t['agent_name']} ({t['agent_phone']}). Arriving in about {t['eta_seconds']} seconds. Open 'My Order' to see the live map."

@app.post("/api/chat")
def chat(req: ChatReq):
    s = sessions.setdefault(req.session, {})
    m = req.message.strip(); low = m.lower()
    log(req.session, "user", m)
    if s.get("intent"):
        i = s["intent"]
        if i in ("refund","complaint","track") and "order_id" not in s:
            n = re.search(r"\d+", m)
            if n and track_info(int(n.group())):
                s["order_id"] = int(n.group())
                if i == "track": sessions.pop(req.session, None); reply = track_text(s["order_id"])
                else: reply = "Thanks! Please describe the issue in a sentence or two."
            else: reply = "I couldn't find that order. Please send a valid order number."
        else:
            tid = make_ticket(i, s.get("order_id"), m); sessions.pop(req.session, None)
            reply = {"refund": f"Your refund request is registered (ticket #{tid}). Our team will review it within 24 hours.",
                     "complaint": f"Sorry about that. Complaint registered as ticket #{tid}. We will contact you soon.",
                     "suggestion": f"Thank you! Suggestion saved as #{tid}."}[i]
    else:
        i = detect(low)
        if i:
            s["intent"] = i
            if req.order_id and i in ("refund","complaint","track"): s["order_id"] = req.order_id
            if i == "track" and "order_id" in s: sessions.pop(req.session, None); reply = track_text(s["order_id"])
            elif i == "suggestion": reply = "We'd love to hear it! Please type your suggestion."
            elif "order_id" in s: reply = f"I'm sorry about that. Regarding order #{s['order_id']}, please describe the issue."
            else: reply = "Sure. Please send your order number."
        elif any(w in low for w in ["hi","hello","hey"]): reply = "Hi! I'm PG Assistant. I can track your order, handle refunds, complaints or suggestions."
        else: reply = "I can help with: tracking an order, a refund, a complaint, or a suggestion."
    log(req.session, "bot", reply)
    return {"reply": reply}

# ---------- Admin ----------
@app.get("/api/admin/tickets")
def tickets():
    c = db(); r = [dict(x) for x in c.execute("SELECT * FROM tickets ORDER BY id DESC")]; c.close(); return r
@app.get("/api/admin/orders")
def orders():
    c = db(); r = [dict(x) for x in c.execute("SELECT * FROM orders ORDER BY id DESC")]; c.close(); return r
@app.post("/api/admin/tickets/{tid}/resolve")
def resolve(tid: int):
    c = db(); c.execute("UPDATE tickets SET status='Resolved' WHERE id=?", (tid,)); c.commit(); c.close(); return {"ok": True}
# ---------- Seller (add / delete items, manage stock) ----------
SELLER_KEY = "pg123"
def auth(k):
    if k != SELLER_KEY: raise HTTPException(401, "Wrong seller key")
class ProdReq(BaseModel):
    name: str; category: str; price: float; emoji: str = "📦"; stock: int = 0
class EditReq(BaseModel):
    price: Optional[float] = None; stock: Optional[int] = None
@app.get("/api/seller/products")
def s_list(x_key: str = Header("")):
    auth(x_key); c = db(); r = [dict(x) for x in c.execute("SELECT * FROM products WHERE active=1 ORDER BY category,name")]; c.close(); return r
@app.post("/api/seller/products")
def s_add(p: ProdReq, x_key: str = Header("")):
    auth(x_key); c = db()
    c.execute("INSERT INTO products(name,category,price,emoji,stock,active) VALUES(?,?,?,?,?,1)", (p.name.strip(), p.category.strip(), p.price, p.emoji or "📦", max(0, p.stock)))
    c.commit(); c.close(); return {"ok": True}
@app.put("/api/seller/products/{pid}")
def s_edit(pid: int, e: EditReq, x_key: str = Header("")):
    auth(x_key); c = db()
    if e.price is not None: c.execute("UPDATE products SET price=? WHERE id=?", (e.price, pid))
    if e.stock is not None: c.execute("UPDATE products SET stock=? WHERE id=?", (max(0, e.stock), pid))
    c.commit(); c.close(); return {"ok": True}
@app.delete("/api/seller/products/{pid}")
def s_del(pid: int, x_key: str = Header("")):
    auth(x_key); c = db(); c.execute("UPDATE products SET active=0 WHERE id=?", (pid,)); c.commit(); c.close(); return {"ok": True}
@app.get("/seller")
def seller_page(): return FileResponse("static/seller.html")

@app.get("/admin")
def admin(): return FileResponse("static/admin.html")
app.mount("/", StaticFiles(directory="static", html=True), name="static")
