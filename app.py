import os
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
import tempfile

app = Flask(__name__, template_folder=".", instance_path=tempfile.gettempdir())
app.secret_key = os.environ.get("SECRET_KEY", "super-secret-ecommerce-key")

local_db = os.path.join(tempfile.gettempdir(), "ecommerce.db")
db_url = os.environ.get("DATABASE_URL", f"sqlite:///{local_db}")
if db_url.startswith("postgres://"):
    db_url = db_url.replace("postgres://", "postgresql+psycopg://", 1)
elif db_url.startswith("postgresql://"):
    db_url = db_url.replace("postgresql://", "postgresql+psycopg://", 1)


app.config["SQLALCHEMY_DATABASE_URI"] = db_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db = SQLAlchemy(app)
# --- DATABASE MODELS ---
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    is_admin = db.Column(db.Boolean, default=False)

class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    price = db.Column(db.Float, nullable=False)
    description = db.Column(db.Text, nullable=False)
    image_url = db.Column(db.String(300), default="https://placeholder.com")
    stock = db.Column(db.Integer, default=10)

class Order(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    customer_name = db.Column(db.String(100), nullable=False)
    address = db.Column(db.Text, nullable=False)
    items_json = db.Column(db.Text, nullable=False)
    total_amount = db.Column(db.Float, nullable=False)
    status = db.Column(db.String(50), default="Order Placed")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

# --- INITIALIZE DB & SEED DEFAULT DATA ---
with app.app_context():
    db.create_all()
    if not User.query.filter_by(email="admin@store.com").first():
        admin = User(
            name="Store Admin",
            email="admin@store.com",
            password=generate_password_hash("admin123"),
            is_admin=True
        )
        db.session.add(admin)
        if Product.query.count() == 0:
            sample_products = [
            Product(name="Wireless Noise-Canceling Headphones", price=2499.0, description="Deep bass, 30-hour battery life, Bluetooth 5.3.", image_url="https://placehold.co", stock=15),
            Product(name="Smart Fitness Watch", price=1999.0, description="Heart rate monitor, step tracker, waterproof design.", image_url="https://placehold.co", stock=20),
            Product(name="Mechanical Gaming Keyboard", price=3299.0, description="RGB backlit keys with tactile blue switches.", image_url="https://placehold.co", stock=10),
        ]
        db.session.bulk_save_objects(sample_products)
    db.session.commit()

# --- STOREFRONT & CART ROUTES ---
@app.route("/")
def index():
    products = Product.query.all()
    return render_template("index.html", products=products)

@app.route("/add-to-cart/<int:product_id>", methods=["POST"])
def add_to_cart(product_id):
    cart = session.get("cart", {})
    pid = str(product_id)
    cart[pid] = cart.get(pid, 0) + 1
    session["cart"] = cart
    flash("Item added to cart!", "success")
    return redirect(url_for("index"))

@app.route("/cart")
def view_cart():
    cart = session.get("cart", {})
    cart_items = []
    total = 0
    for pid, qty in cart.items():
        product = Product.query.get(int(pid))
        if product:
            subtotal = product.price * qty
            total += subtotal
            cart_items.append({"product": product, "qty": qty, "subtotal": subtotal})
    return render_template("cart.html", cart_items=cart_items, total=total)

@app.route("/remove-from-cart/<int:product_id>")
def remove_from_cart(product_id):
    cart = session.get("cart", {})
    cart.pop(str(product_id), None)
    session["cart"] = cart
    return redirect(url_for("view_cart"))

@app.route("/checkout", methods=["POST"])
def checkout():
    if "user_id" not in session:
        flash("Please login to place an order.", "warning")
        return redirect(url_for("login"))

    cart = session.get("cart", {})
    if not cart:
        return redirect(url_for("index"))

    address = request.form.get("address")
    items_summary = []
    total = 0

    for pid, qty in cart.items():
        product = Product.query.get(int(pid))
        if product and product.stock >= qty:
            product.stock -= qty
            total += product.price * qty
            items_summary.append(f"{product.name} (x{qty})")

    new_order = Order(
        user_id=session["user_id"],
        customer_name=session["user_name"],
        address=address,
        items_json=", ".join(items_summary),
        total_amount=total,
        status="Order Placed"
    )
    db.session.add(new_order)
    db.session.commit()
    session["cart"] = {}
    flash("Order placed successfully!", "success")
    return redirect(url_for("my_orders"))

@app.route("/orders")
def my_orders():
    if "user_id" not in session:
        return redirect(url_for("login"))
    orders = Order.query.filter_by(user_id=session["user_id"]).order_by(Order.created_at.desc()).all()
    return render_template("orders.html", orders=orders)

# --- AUTHENTICATION ROUTES ---
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name")
        email = request.form.get("email")
        password = generate_password_hash(request.form.get("password"))
        if User.query.filter_by(email=email).first():
            flash("Email already registered.", "danger")
            return redirect(url_for("register"))
        user = User(name=name, email=email, password=password, is_admin=False)
        db.session.add(user)
        db.session.commit()
        flash("Registration successful! Please login.", "success")
        return redirect(url_for("login"))
    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email")
        password = request.form.get("password")
        user = User.query.filter_by(email=email).first()
        if user and check_password_hash(user.password, password):
            session["user_id"] = user.id
            session["user_name"] = user.name
            session["is_admin"] = user.is_admin
            return redirect(url_for("admin_dashboard" if user.is_admin else "index"))
        flash("Invalid credentials.", "danger")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))

# --- ADMIN ROUTES ---
@app.route("/admin")
def admin_dashboard():
    if not session.get("is_admin"):
        flash("Admin access required.", "danger")
        return redirect(url_for("login"))
    products = Product.query.all()
    orders = Order.query.order_by(Order.created_at.desc()).all()
    return render_template("admin.html", products=products, orders=orders)

@app.route("/admin/add-product", methods=["POST"])
def add_product():
    if not session.get("is_admin"):
        return redirect(url_for("login"))
    product = Product(
        name=request.form.get("name"),
        price=float(request.form.get("price")),
        description=request.form.get("description"),
        image_url=request.form.get("image_url") or "https://placeholder.com",
        stock=int(request.form.get("stock"))
    )
    db.session.add(product)
    db.session.commit()
    flash("Product added!", "success")
    return redirect(url_for("admin_dashboard"))

@app.route("/admin/delete-product/<int:product_id>")
def delete_product(product_id):
    if not session.get("is_admin"):
        return redirect(url_for("login"))
    product = Product.query.get_or_404(product_id)
    db.session.delete(product)
    db.session.commit()
    flash("Product deleted.", "info")
    return redirect(url_for("admin_dashboard"))

@app.route("/admin/update-order/<int:order_id>", methods=["POST"])
def update_order(order_id):
    if not session.get("is_admin"):
        return redirect(url_for("login"))
    order = Order.query.get_or_404(order_id)
    order.status = request.form.get("status")
    db.session.commit()
    flash(f"Order #{order.id} updated to {order.status}.", "success")
    return redirect(url_for("admin_dashboard"))

# --- BACKEND REST APIs ---
@app.route("/api/products", methods=["GET"])
def api_products():
    products = Product.query.all()
    return jsonify([
        {"id": p.id, "name": p.name, "price": p.price, "stock": p.stock, "description": p.description}
        for p in products
    ])

@app.route("/api/orders", methods=["GET"])
def api_orders():
    orders = Order.query.all()
    return jsonify([
        {"id": o.id, "customer": o.customer_name, "items": o.items_json, "total": o.total_amount, "status": o.status}
        for o in orders
    ])

if __name__ == "__main__":
    app.run(debug=True)
