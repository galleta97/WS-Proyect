"""
Endpoints JSON del dashboard y del módulo de inventario.

Todos exigen sesión iniciada. El registro de movimientos solo acepta JSON,
así un formulario de otro sitio no puede enviarlo con la cookie del usuario.
"""

from datetime import date, datetime, timedelta

from flask import Blueprint, jsonify, request
from flask_login import current_user, login_required
from sqlalchemy import func, or_

from extensions import db
from inventory import (InventoryError, create_product, create_supplier, dashboard_summary,
                       register_movement, stock_status, update_product)
from models import Category, Product, StockAlert, StockMovement, Supplier

inventory_api_bp = Blueprint("inventory_api", __name__, url_prefix="/api")


@inventory_api_bp.route("/dashboard/summary")
@login_required
def summary():
    # El precio propio sale del catálogo de la ferretería (Product.sale_price);
    # todas las tiendas capturadas, Promart y Sodimac incluidas, son competencia.
    return jsonify(dashboard_summary(reference_retail_code=None))


def _product_json(p, open_alerts=None, last_moves=None):
    d = p.to_dict()
    d["categoryId"] = p.category_id
    d["status"] = "SIN_STOCK" if p.stock == 0 else stock_status(p)
    d["stockValue"] = round(float(p.cost) * p.stock, 2)
    if open_alerts is not None:
        alert = open_alerts.get(p.id)
        d["alertSince"] = alert.created_at.isoformat(timespec="minutes") if alert else None
    if last_moves is not None:
        last = last_moves.get(p.id)
        d["lastMovement"] = last.isoformat(timespec="minutes") if last else None
    return d


def _json_body():
    if not request.is_json:
        return None, (jsonify({"error": "Se esperaba JSON."}), 415)
    return request.get_json(silent=True) or {}, None


@inventory_api_bp.route("/inventory/products")
@login_required
def products():
    """Stock de todos los productos, con su valorización, alerta y último movimiento."""
    q = Product.query
    if request.args.get("all") != "1":
        q = q.filter_by(active=True)
    term = request.args.get("q", "").strip()
    if term:
        like = f"%{term}%"
        q = q.filter(or_(Product.code.ilike(like), Product.name.ilike(like)))
    rows = q.order_by(Product.code).limit(2000).all()
    open_alerts = {a.product_id: a for a in StockAlert.query.filter_by(status="ABIERTA").all()}
    last_moves = dict(db.session.query(StockMovement.product_id, func.max(StockMovement.created_at))
                      .group_by(StockMovement.product_id).all())
    return jsonify([_product_json(p, open_alerts, last_moves) for p in rows])


@inventory_api_bp.route("/inventory/products", methods=["POST"])
@login_required
def create_product_api():
    body, error = _json_body()
    if error:
        return error
    try:
        product = create_product(body, current_user.id)
    except InventoryError as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 400
    return jsonify(_product_json(product)), 201


@inventory_api_bp.route("/inventory/products/<int:product_id>", methods=["PUT"])
@login_required
def update_product_api(product_id):
    body, error = _json_body()
    if error:
        return error
    try:
        product = update_product(product_id, body)
    except InventoryError as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 400
    return jsonify(_product_json(product))


@inventory_api_bp.route("/inventory/categories")
@login_required
def categories():
    rows = Category.query.order_by(Category.code).all()
    return jsonify([c.to_dict() for c in rows])


@inventory_api_bp.route("/inventory/suppliers", methods=["POST"])
@login_required
def create_supplier_api():
    body, error = _json_body()
    if error:
        return error
    try:
        supplier = create_supplier(body)
    except InventoryError as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 400
    return jsonify(supplier.to_dict()), 201


@inventory_api_bp.route("/inventory/suppliers")
@login_required
def suppliers():
    rows = Supplier.query.filter_by(active=True).order_by(Supplier.business_name).all()
    return jsonify([s.to_dict() for s in rows])


@inventory_api_bp.route("/inventory/products/<int:product_id>/kardex")
@login_required
def kardex(product_id):
    product = db.session.get(Product, product_id)
    if product is None:
        return jsonify({"error": "Producto no encontrado."}), 404
    q = StockMovement.query.filter_by(product_id=product_id)
    try:
        if request.args.get("desde"):
            q = q.filter(StockMovement.created_at >= datetime.combine(date.fromisoformat(request.args["desde"]), datetime.min.time()))
        if request.args.get("hasta"):
            q = q.filter(StockMovement.created_at < datetime.combine(date.fromisoformat(request.args["hasta"]) + timedelta(days=1), datetime.min.time()))
    except ValueError:
        return jsonify({"error": "Fecha no válida (usa AAAA-MM-DD)."}), 400
    total = q.count()
    moves = (q.order_by(StockMovement.created_at.desc(), StockMovement.id.desc())
             .limit(1000).all())
    alert = StockAlert.query.filter_by(product_id=product_id, status="ABIERTA").first()
    data = _product_json(product)
    data["openAlert"] = alert.to_dict() if alert else None
    return jsonify({"product": data, "movements": [m.to_dict() for m in moves], "total": total})


@inventory_api_bp.route("/inventory/movements", methods=["POST"])
@login_required
def create_movement():
    if not request.is_json:
        return jsonify({"error": "Se esperaba JSON."}), 415
    body = request.get_json(silent=True) or {}
    try:
        movement, alert = register_movement(
            product_id=body.get("productId"),
            movement_type=body.get("type"),
            quantity=body.get("quantity"),
            user_id=current_user.id,
            supplier_id=body.get("supplierId"),
            reason=body.get("reason"),
        )
    except InventoryError as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 400
    data = _product_json(movement.product)
    return jsonify({
        "movement": movement.to_dict(),
        "product": data,
        "alertOpened": alert.to_dict() if alert else None,
    }), 201
