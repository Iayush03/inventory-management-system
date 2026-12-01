
from flask import Flask, render_template, request, redirect, url_for, session, flash
from functools import wraps
from contextlib import contextmanager
from werkzeug.security import generate_password_hash, check_password_hash
import sqlite3
import uuid

from database import get_connection, init_db

app = Flask(__name__)
app.secret_key = "inventory-demo-secret-change-before-deployment"

init_db()


@contextmanager
def database():
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def current_user_id():
    return session.get("user_id")


def login_required(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        if not current_user_id():
            return redirect(url_for("login"))
        return func(*args, **kwargs)
    return wrapper


# HOME
@app.route("/")
def home():
    if current_user_id():
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))


# REGISTER
@app.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "POST":

        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not username or not password:
            flash("Please fill all fields.")
            return redirect(url_for("register"))

        if password != confirm_password:
            flash("Passwords do not match.")
            return redirect(url_for("register"))

        if len(password) < 6:
            flash("Password must be at least 6 characters.")
            return redirect(url_for("register"))

        user_code = "USER" + uuid.uuid4().hex[:8].upper()
        password_hash = generate_password_hash(password)

        try:
            with database() as conn:
                conn.execute("""
                    INSERT INTO users
                    (user_code, username, password_hash)
                    VALUES (?, ?, ?)
                """, (user_code, username, password_hash))

            flash("Account created successfully. Please login.")
            return redirect(url_for("login"))

        except sqlite3.IntegrityError:
            flash("Username already exists.")

    return render_template("register.html")


# LOGIN
@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        with database() as conn:
            user = conn.execute("""
                SELECT * FROM users WHERE username = ?
            """, (username,)).fetchone()

        if user and check_password_hash(user["password_hash"], password):

            session["user_id"] = user["id"]
            session["user_code"] = user["user_code"]
            session["admin"] = user["username"]

            flash("Login successful!")
            return redirect(url_for("dashboard"))

        flash("Invalid username or password.")

    return render_template("login.html")


# LOGOUT
@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# DASHBOARD
@app.route("/dashboard")
@login_required
def dashboard():

    uid = current_user_id()

    with database() as conn:

        total_products = conn.execute("""
            SELECT COUNT(*) FROM products WHERE user_id = ?
        """, (uid,)).fetchone()[0]

        total_stock = conn.execute("""
            SELECT COALESCE(SUM(quantity), 0)
            FROM products WHERE user_id = ?
        """, (uid,)).fetchone()[0]

        low_stock = conn.execute("""
            SELECT COUNT(*) FROM products
            WHERE user_id = ? AND quantity <= 5
        """, (uid,)).fetchone()[0]

        total_sales = conn.execute("""
            SELECT COALESCE(SUM(total_amount), 0)
            FROM sales WHERE user_id = ?
        """, (uid,)).fetchone()[0]

        recent_sales = conn.execute("""
            SELECT sales.*, products.name AS product_name
            FROM sales
            JOIN products ON sales.product_id = products.id
            WHERE sales.user_id = ?
            ORDER BY sales.id DESC LIMIT 5
        """, (uid,)).fetchall()

        low_stock_products = conn.execute("""
            SELECT * FROM products
            WHERE user_id = ? AND quantity <= 5
            ORDER BY quantity ASC
        """, (uid,)).fetchall()

    return render_template(
        "dashboard.html",
        total_products=total_products,
        total_stock=total_stock,
        low_stock=low_stock,
        total_sales=total_sales,
        recent_sales=recent_sales,
        low_stock_products=low_stock_products
    )


# PRODUCTS
@app.route("/products")
@login_required
def products():

    uid = current_user_id()
    search = request.args.get("search", "")

    with database() as conn:

        product_list = conn.execute("""
            SELECT * FROM products
            WHERE user_id = ?
            AND (name LIKE ? OR sku LIKE ? OR category LIKE ?)
            ORDER BY id DESC
        """, (
            uid,
            f"%{search}%",
            f"%{search}%",
            f"%{search}%"
        )).fetchall()

    return render_template(
        "products.html",
        products=product_list,
        search=search
    )


# ADD PRODUCT
@app.route("/products/add", methods=["GET", "POST"])
@login_required
def add_product():

    if request.method == "POST":

        name = request.form.get("name", "").strip()
        sku = request.form.get("sku", "").strip()
        category = request.form.get("category", "")
        quantity = int(request.form.get("quantity", 0))
        purchase_price = float(request.form.get("purchase_price", 0))
        selling_price = float(request.form.get("selling_price", 0))

        try:
            with database() as conn:

                conn.execute("""
                    INSERT INTO products
                    (name, sku, category, quantity,
                     purchase_price, selling_price, user_id)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    name,
                    sku,
                    category,
                    quantity,
                    purchase_price,
                    selling_price,
                    current_user_id()
                ))

            flash("Product added successfully!")
            return redirect(url_for("products"))

        except sqlite3.IntegrityError:
            flash("This SKU already exists.")

    return render_template("product_form.html", product=None)


# EDIT PRODUCT
@app.route("/products/edit/<int:product_id>", methods=["GET", "POST"])
@login_required
def edit_product(product_id):

    uid = current_user_id()

    with database() as conn:

        product = conn.execute("""
            SELECT * FROM products
            WHERE id = ? AND user_id = ?
        """, (product_id, uid)).fetchone()

        if product is None:
            flash("Product not found.")
            return redirect(url_for("products"))

        if request.method == "POST":

            name = request.form.get("name", "").strip()
            sku = request.form.get("sku", "").strip()
            category = request.form.get("category", "")
            quantity = int(request.form.get("quantity", 0))
            purchase_price = float(request.form.get("purchase_price", 0))
            selling_price = float(request.form.get("selling_price", 0))

            try:
                conn.execute("""
                    UPDATE products
                    SET name=?, sku=?, category=?, quantity=?,
                        purchase_price=?, selling_price=?
                    WHERE id=? AND user_id=?
                """, (
                    name,
                    sku,
                    category,
                    quantity,
                    purchase_price,
                    selling_price,
                    product_id,
                    uid
                ))

                flash("Product updated successfully!")
                return redirect(url_for("products"))

            except sqlite3.IntegrityError:
                flash("This SKU already exists.")

    return render_template("product_form.html", product=product)


# DELETE PRODUCT
@app.route("/products/delete/<int:product_id>", methods=["GET", "POST"])
@login_required
def delete_product(product_id):

    uid = current_user_id()

    with database() as conn:

        product = conn.execute("""
            SELECT id FROM products
            WHERE id = ? AND user_id = ?
        """, (product_id, uid)).fetchone()

        if product:

            conn.execute("""
                DELETE FROM sales
                WHERE product_id = ? AND user_id = ?
            """, (product_id, uid))

            conn.execute("""
                DELETE FROM stock_movements
                WHERE product_id = ? AND user_id = ?
            """, (product_id, uid))

            conn.execute("""
                DELETE FROM products
                WHERE id = ? AND user_id = ?
            """, (product_id, uid))

            flash("Product deleted successfully!")

        else:
            flash("Product not found.")

    return redirect(url_for("products"))


# STOCK MANAGEMENT
@app.route("/stock", methods=["GET", "POST"])
@login_required
def stock():

    uid = current_user_id()

    with database() as conn:

        if request.method == "POST":

            product_id = int(request.form.get("product_id"))
            movement_type = request.form.get("movement_type")
            quantity = int(request.form.get("quantity", 0))

            product = conn.execute("""
                SELECT * FROM products
                WHERE id = ? AND user_id = ?
            """, (product_id, uid)).fetchone()

            if product and quantity > 0:

                if movement_type == "IN":

                    conn.execute("""
                        UPDATE products
                        SET quantity = quantity + ?
                        WHERE id = ? AND user_id = ?
                    """, (quantity, product_id, uid))

                elif movement_type == "OUT":

                    if product["quantity"] >= quantity:

                        conn.execute("""
                            UPDATE products
                            SET quantity = quantity - ?
                            WHERE id = ? AND user_id = ?
                        """, (quantity, product_id, uid))

                    else:
                        flash("Not enough stock available.")
                        return redirect(url_for("stock"))

                else:
                    flash("Invalid stock movement type.")
                    return redirect(url_for("stock"))

                conn.execute("""
                    INSERT INTO stock_movements
                    (product_id, movement_type, quantity, user_id)
                    VALUES (?, ?, ?, ?)
                """, (product_id, movement_type, quantity, uid))

                flash("Stock updated successfully!")

            else:
                flash("Invalid product or quantity.")

            return redirect(url_for("stock"))

        product_list = conn.execute("""
            SELECT * FROM products
            WHERE user_id = ?
            ORDER BY name
        """, (uid,)).fetchall()

        movements = conn.execute("""
            SELECT stock_movements.*, products.name AS product_name
            FROM stock_movements
            JOIN products ON stock_movements.product_id = products.id
            WHERE stock_movements.user_id = ?
            ORDER BY stock_movements.id DESC
        """, (uid,)).fetchall()

    return render_template(
        "stock.html",
        products=product_list,
        movements=movements
    )


# SALES
@app.route("/sales", methods=["GET", "POST"])
@login_required
def sales():

    uid = current_user_id()

    with database() as conn:

        if request.method == "POST":

            product_id = int(request.form.get("product_id"))
            quantity = int(request.form.get("quantity", 0))

            product = conn.execute("""
                SELECT * FROM products
                WHERE id = ? AND user_id = ?
            """, (product_id, uid)).fetchone()

            if product and quantity > 0:

                if product["quantity"] >= quantity:

                    unit_price = product["selling_price"]
                    total_amount = quantity * unit_price

                    conn.execute("""
                        UPDATE products
                        SET quantity = quantity - ?
                        WHERE id = ? AND user_id = ?
                    """, (quantity, product_id, uid))

                    conn.execute("""
                        INSERT INTO sales
                        (product_id, quantity, unit_price,
                         total_amount, user_id)
                        VALUES (?, ?, ?, ?, ?)
                    """, (
                        product_id,
                        quantity,
                        unit_price,
                        total_amount,
                        uid
                    ))

                    conn.execute("""
                        INSERT INTO stock_movements
                        (product_id, movement_type, quantity, user_id)
                        VALUES (?, 'OUT', ?, ?)
                    """, (product_id, quantity, uid))

                    flash("Sale recorded successfully!")

                else:
                    flash("Not enough stock available.")

            else:
                flash("Invalid product or quantity.")

            return redirect(url_for("sales"))

        product_list = conn.execute("""
            SELECT * FROM products
            WHERE user_id = ? AND quantity > 0
            ORDER BY name
        """, (uid,)).fetchall()

        sales_list = conn.execute("""
            SELECT sales.*, products.name AS product_name
            FROM sales
            JOIN products ON sales.product_id = products.id
            WHERE sales.user_id = ?
            ORDER BY sales.id DESC
        """, (uid,)).fetchall()

    return render_template(
        "sales.html",
        products=product_list,
        sales=sales_list
    )


# REPORTS
@app.route("/reports")
@login_required
def reports():

    uid = current_user_id()

    with database() as conn:

        sales_list = conn.execute("""
            SELECT sales.*, products.name AS product_name
            FROM sales
            JOIN products ON sales.product_id = products.id
            WHERE sales.user_id = ?
            ORDER BY sales.id DESC
        """, (uid,)).fetchall()

        total_revenue = conn.execute("""
            SELECT COALESCE(SUM(total_amount), 0)
            FROM sales WHERE user_id = ?
        """, (uid,)).fetchone()[0]

        total_transactions = conn.execute("""
            SELECT COUNT(*) FROM sales WHERE user_id = ?
        """, (uid,)).fetchone()[0]

        total_stock_value = conn.execute("""
            SELECT COALESCE(SUM(quantity * purchase_price), 0)
            FROM products WHERE user_id = ?
        """, (uid,)).fetchone()[0]

    return render_template(
        "reports.html",
        sales=sales_list,
        total_revenue=total_revenue,
        total_transactions=total_transactions,
        total_stock_value=total_stock_value
    )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
