"""
Modelos de datos para el dashboard de pricing intelligence.

Reflejan la misma forma de entidades que encontramos al mapear la
plataforma de referencia (3Eye): Categorías, Marcas, Retailers,
Importadoras, Importaciones (aduana), Precios de "Web Homes" (scraping de
imágenes de home pages), Eventos de marketing, Features, y una tabla de
"price matrix" para la vista de Top Sales / ranking de ventas.
"""

from datetime import date, datetime
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

from extensions import db


# ---------------------------------------------------------------------------
# Usuarios (autenticación)
# ---------------------------------------------------------------------------

class User(db.Model, UserMixin):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(160), nullable=False)
    email = db.Column(db.String(200), nullable=False, unique=True, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    def set_password(self, raw_password):
        self.password_hash = generate_password_hash(raw_password)

    def check_password(self, raw_password):
        return check_password_hash(self.password_hash, raw_password)


# ---------------------------------------------------------------------------
# Catálogos base
# ---------------------------------------------------------------------------

class Category(db.Model):
    __tablename__ = "categories"
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(120), nullable=False, unique=True)

    def to_dict(self):
        return {"id": self.id, "code": self.code}


class Retail(db.Model):
    __tablename__ = "retails"
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(120), nullable=False, unique=True)
    color = db.Column(db.String(20), nullable=True)

    def to_dict(self):
        return {"id": self.id, "code": self.code, "color": self.color}


class Brand(db.Model):
    __tablename__ = "brands"
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(160), nullable=False)

    category_ids = db.relationship(
        "Category", secondary="brand_categories", lazy="joined"
    )
    retail_ids = db.relationship(
        "Retail", secondary="brand_retails", lazy="joined"
    )

    def to_dict(self):
        return {
            "id": self.id,
            "code": self.code,
            "categoryIds": [c.id for c in self.category_ids],
            "retailIds": [r.id for r in self.retail_ids],
        }


brand_categories = db.Table(
    "brand_categories",
    db.Column("brand_id", db.Integer, db.ForeignKey("brands.id"), primary_key=True),
    db.Column("category_id", db.Integer, db.ForeignKey("categories.id"), primary_key=True),
)

brand_retails = db.Table(
    "brand_retails",
    db.Column("brand_id", db.Integer, db.ForeignKey("brands.id"), primary_key=True),
    db.Column("retail_id", db.Integer, db.ForeignKey("retails.id"), primary_key=True),
)


class Importer(db.Model):
    __tablename__ = "importers"
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(200), nullable=False)
    is_demo = db.Column(db.Boolean, nullable=False, default=False, server_default=db.text("0"))

    def to_dict(self):
        return {"id": self.id, "code": self.code}


class Feature(db.Model):
    __tablename__ = "features"
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(80), nullable=False)
    category_id = db.Column(db.Integer, db.ForeignKey("categories.id"), nullable=True)

    def to_dict(self):
        return {
            "id": self.id,
            "code": self.code,
            "categoryIds": [self.category_id] if self.category_id else [],
        }


class MktEvent(db.Model):
    __tablename__ = "mkt_events"
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(120), nullable=False)
    from_date = db.Column(db.Date, nullable=False)
    to_date = db.Column(db.Date, nullable=False)
    year = db.Column(db.Integer, nullable=False)

    def to_dict(self):
        return {
            "id": self.id,
            "code": self.code,
            "fromDate": self.from_date.isoformat(),
            "toDate": self.to_date.isoformat(),
            "year": self.year,
        }


# ---------------------------------------------------------------------------
# Importaciones (aduana)
# ---------------------------------------------------------------------------

class ImportRecord(db.Model):
    __tablename__ = "import_records"
    id = db.Column(db.Integer, primary_key=True)
    date = db.Column(db.Date, nullable=False, default=date.today)
    category_id = db.Column(db.Integer, db.ForeignKey("categories.id"), nullable=False)
    brand_id = db.Column(db.Integer, db.ForeignKey("brands.id"), nullable=True)
    product_code = db.Column(db.String(120), nullable=False)
    importer_id = db.Column(db.Integer, db.ForeignKey("importers.id"), nullable=True)
    description = db.Column(db.Text, nullable=True)
    cost = db.Column(db.Numeric(12, 4), nullable=False, default=0)
    quantity = db.Column(db.Integer, nullable=False, default=0)
    aduana_code = db.Column(db.String(60), nullable=True)
    feature1 = db.Column(db.String(40), nullable=True)
    feature2 = db.Column(db.String(80), nullable=True)
    origin = db.Column(db.String(120), nullable=True)
    is_demo = db.Column(db.Boolean, nullable=False, default=False, server_default=db.text("0"))

    category = db.relationship("Category")
    brand = db.relationship("Brand")
    importer = db.relationship("Importer")

    def to_dict(self):
        return {
            "date": self.date.isoformat(),
            "categoryId": self.category_id,
            "category": self.category.code if self.category else None,
            "brand": self.brand.code if self.brand else None,
            "productCode": self.product_code,
            "importer": self.importer.code if self.importer else None,
            "description": self.description,
            "cost": str(self.cost),
            "quantity": self.quantity,
            "amount": float(self.cost) * self.quantity,
            "aduanaCode": self.aduana_code,
            "feature1": self.feature1,
            "feature2": self.feature2,
            "origin": self.origin,
        }


# ---------------------------------------------------------------------------
# Web Homes (precios extraídos de imágenes del home de cada retailer)
# ---------------------------------------------------------------------------

class WebHome(db.Model):
    __tablename__ = "web_homes"
    id = db.Column(db.Integer, primary_key=True)
    country = db.Column(db.String(10), nullable=True)
    retail_id = db.Column(db.Integer, db.ForeignKey("retails.id"), nullable=False)
    url = db.Column(db.String(300), nullable=False)
    created_at = db.Column(db.Date, nullable=False, default=date.today)
    is_demo = db.Column(db.Boolean, nullable=False, default=False, server_default=db.text("0"))

    retail = db.relationship("Retail")

    def to_dict(self):
        return {
            "id": self.id,
            "country": self.country,
            "retailId": self.retail_id,
            "retail": self.retail.code if self.retail else None,
            "createdAt": self.created_at.isoformat(),
            "url": self.url,
        }


class WebHomePrice(db.Model):
    __tablename__ = "web_home_prices"
    id = db.Column(db.Integer, primary_key=True)
    date = db.Column(db.Date, nullable=False, default=date.today)
    retail_id = db.Column(db.Integer, db.ForeignKey("retails.id"), nullable=False)
    brand_id = db.Column(db.Integer, db.ForeignKey("brands.id"), nullable=True)
    product = db.Column(db.String(200), nullable=False)
    actual = db.Column(db.Numeric(12, 2), nullable=True)
    offer = db.Column(db.Numeric(12, 2), nullable=True)
    normal = db.Column(db.Numeric(12, 2), nullable=True)
    discounts = db.Column(db.String(60), nullable=True)
    description = db.Column(db.Text, nullable=True)
    is_demo = db.Column(db.Boolean, nullable=False, default=False, server_default=db.text("0"))

    retail = db.relationship("Retail")
    brand = db.relationship("Brand")

    def to_dict(self):
        return {
            "date": self.date.isoformat(),
            "retail": self.retail.code if self.retail else None,
            "brand": self.brand.code if self.brand else None,
            "product": self.product,
            "actual": float(self.actual) if self.actual is not None else None,
            "offer": float(self.offer) if self.offer is not None else None,
            "normal": float(self.normal) if self.normal is not None else None,
            "discounts": self.discounts,
            "description": self.description,
        }


# ---------------------------------------------------------------------------
# Price matrix / Top Sales (búsqueda de precios por tienda + ranking)
# ---------------------------------------------------------------------------

class PriceEntry(db.Model):
    """
    Una fila = 1 producto con su precio en una tienda específica y una fecha.
    La vista "Top Sales" filtra esto por has_sales_rank=True y ordena por
    sales_rank; la vista "Search" normal ignora el ranking y solo compara
    precios entre tiendas para un mismo producto.
    """
    __tablename__ = "price_entries"
    id = db.Column(db.Integer, primary_key=True)
    date = db.Column(db.Date, nullable=False, default=date.today)
    category_id = db.Column(db.Integer, db.ForeignKey("categories.id"), nullable=False)
    retail_id = db.Column(db.Integer, db.ForeignKey("retails.id"), nullable=False)
    brand_id = db.Column(db.Integer, db.ForeignKey("brands.id"), nullable=True)
    product_code = db.Column(db.String(160), nullable=False)
    min_price = db.Column(db.Numeric(12, 2), nullable=False)
    has_sales_rank = db.Column(db.Boolean, nullable=False, default=False)
    sales_rank = db.Column(db.Integer, nullable=True)
    # Fase 4: disponibilidad de stock en esa tienda para ese SKU. Nullable
    # porque una fuente de datos que no reporte stock (ej. un scraper viejo
    # sin ese campo aún) no debe forzar un valor falso — None = "no se sabe".
    is_available = db.Column(db.Boolean, nullable=True)
    # Quién vende el producto DENTRO de esa tienda (en promart.pe, por ejemplo,
    # hay productos publicados por Plaza Vea, Carsa u otros vendedores).
    # Nullable: una fuente que no informe vendedor no debe forzar un valor.
    seller = db.Column(db.String(160), nullable=True)
    # Lo que muestra la web de ese listado (capturas reales):
    list_price = db.Column(db.Numeric(12, 2), nullable=True)   # precio de lista (tachado)
    card_price = db.Column(db.Numeric(12, 2), nullable=True)   # precio con tarjeta, si se logra leer
    listing_ref = db.Column(db.String(80), nullable=True)      # id del producto en esa tienda: varios listados pueden ser el mismo modelo
    url = db.Column(db.String(300), nullable=True)             # URL publica del producto en la tienda
    name = db.Column(db.String(300), nullable=True)            # nombre tal como lo publica la tienda
    ean = db.Column(db.String(20), nullable=True)              # solo si es un EAN-13 valido
    # True en los precios inventados por generar_datos_demo.py (historial de
    # demostración). Los precios capturados de verdad quedan en False.
    is_demo = db.Column(db.Boolean, nullable=False, default=False, server_default=db.text("0"))

    category = db.relationship("Category")
    retail = db.relationship("Retail")
    brand = db.relationship("Brand")

    def to_dict(self):
        return {
            "date": self.date.isoformat(),
            "category": self.category.code if self.category else None,
            "product": self.product_code,
            "brand": self.brand.code if self.brand else None,
            "retail": self.retail.code if self.retail else None,
            "minPrice": float(self.min_price),
            "salesRank": self.sales_rank,
            "isAvailable": self.is_available,
            "seller": self.seller,
            "url": self.url,
        }


# ---------------------------------------------------------------------------
# Alertas (Fase 3: cambios de precio; Fase 4 reutiliza esto para stock)
# ---------------------------------------------------------------------------

class PriceAlert(db.Model):
    """
    Un registro por cada cambio detectado (de precio o de stock) para un
    SKU en una tienda. `alert_type` distingue el tipo; `previous_value` y
    `new_value` se guardan como texto para poder reutilizar la misma tabla
    tanto para "1899.90" -> "1799.90" (precio) como para
    "disponible" -> "agotado" (stock, Fase 4).
    """
    __tablename__ = "price_alerts"
    id = db.Column(db.Integer, primary_key=True)
    product_code = db.Column(db.String(160), nullable=False)
    retail_id = db.Column(db.Integer, db.ForeignKey("retails.id"), nullable=False)
    alert_type = db.Column(db.String(30), nullable=False, default="price_change")
    previous_value = db.Column(db.String(60), nullable=True)
    new_value = db.Column(db.String(60), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    notified = db.Column(db.Boolean, nullable=False, default=False)
    notify_error = db.Column(db.String(300), nullable=True)
    is_demo = db.Column(db.Boolean, nullable=False, default=False, server_default=db.text("0"))

    retail = db.relationship("Retail")

    def to_dict(self):
        return {
            "id": self.id,
            "productCode": self.product_code,
            "retail": self.retail.code if self.retail else None,
            "alertType": self.alert_type,
            "previousValue": self.previous_value,
            "newValue": self.new_value,
            "createdAt": self.created_at.isoformat(),
            "notified": self.notified,
            "notifyError": self.notify_error,
        }


# ---------------------------------------------------------------------------
# Inventario (Vigía): catálogo propio, proveedores, kardex y alertas
# de stock mínimo. Corresponde a las entidades producto, proveedor,
# movimiento_inventario y alerta (tipo STOCK) del Capítulo 2.
# ---------------------------------------------------------------------------

MOVEMENT_TYPES = ("ENTRADA", "SALIDA", "AJUSTE")


class Supplier(db.Model):
    __tablename__ = "suppliers"
    id = db.Column(db.Integer, primary_key=True)
    ruc = db.Column(db.String(11), nullable=False, unique=True)
    business_name = db.Column(db.String(200), nullable=False)
    phone = db.Column(db.String(20), nullable=True)
    email = db.Column(db.String(150), nullable=True)
    active = db.Column(db.Boolean, nullable=False, default=True)

    def to_dict(self):
        return {"id": self.id, "ruc": self.ruc, "name": self.business_name}


class Product(db.Model):
    """Producto propio del negocio. `price_code` lo enlaza con los precios
    capturados de la competencia (PriceEntry.product_code)."""
    __tablename__ = "products"
    __table_args__ = (
        db.CheckConstraint("cost >= 0", name="ck_products_cost"),
        db.CheckConstraint("sale_price >= 0", name="ck_products_sale_price"),
        db.CheckConstraint("stock >= 0", name="ck_products_stock"),
        db.CheckConstraint("min_stock >= 0", name="ck_products_min_stock"),
    )
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), nullable=False, unique=True)
    name = db.Column(db.String(200), nullable=False)
    category_id = db.Column(db.Integer, db.ForeignKey("categories.id"), nullable=False)
    unit = db.Column(db.String(20), nullable=False, default="unidad")
    cost = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    sale_price = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    stock = db.Column(db.Integer, nullable=False, default=0)
    min_stock = db.Column(db.Integer, nullable=False, default=0)
    active = db.Column(db.Boolean, nullable=False, default=True)
    price_code = db.Column(db.String(160), nullable=True, index=True)

    category = db.relationship("Category")

    def to_dict(self):
        return {
            "id": self.id,
            "code": self.code,
            "name": self.name,
            "category": self.category.code if self.category else None,
            "unit": self.unit,
            "cost": float(self.cost),
            "salePrice": float(self.sale_price),
            "stock": self.stock,
            "minStock": self.min_stock,
            "active": self.active,
            "priceCode": self.price_code,
        }


class StockMovement(db.Model):
    """Una fila del kardex: entrada, salida o ajuste, con el stock resultante."""
    __tablename__ = "stock_movements"
    __table_args__ = (
        db.CheckConstraint("quantity <> 0", name="ck_movements_quantity"),
        db.CheckConstraint("resulting_stock >= 0", name="ck_movements_resulting_stock"),
        db.CheckConstraint("type IN ('ENTRADA', 'SALIDA', 'AJUSTE')", name="ck_movements_type"),
        db.Index("ix_movements_product_date", "product_id", "created_at"),
    )
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    supplier_id = db.Column(db.Integer, db.ForeignKey("suppliers.id"), nullable=True)
    type = db.Column(db.String(10), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)          # negativa en salidas
    resulting_stock = db.Column(db.Integer, nullable=False)
    reason = db.Column(db.String(200), nullable=True)          # motivo o n.° de guía
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)

    product = db.relationship("Product")
    user = db.relationship("User")
    supplier = db.relationship("Supplier")

    def to_dict(self):
        return {
            "id": self.id,
            "productId": self.product_id,
            "type": self.type,
            "quantity": self.quantity,
            "resultingStock": self.resulting_stock,
            "reason": self.reason,
            "supplier": self.supplier.business_name if self.supplier else None,
            "user": self.user.name if self.user else None,
            "createdAt": self.created_at.isoformat(timespec="minutes"),
        }


class StockAlert(db.Model):
    """Alerta de stock mínimo: se abre al llegar al mínimo y se cierra sola
    cuando una entrada o ajuste deja el stock por encima de él."""
    __tablename__ = "stock_alerts"
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), nullable=False)
    message = db.Column(db.String(255), nullable=False)
    status = db.Column(db.String(10), nullable=False, default="ABIERTA")
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)
    closed_at = db.Column(db.DateTime, nullable=True)

    product = db.relationship("Product")

    def to_dict(self):
        return {
            "id": self.id,
            "productId": self.product_id,
            "product": self.product.name if self.product else None,
            "message": self.message,
            "status": self.status,
            "createdAt": self.created_at.isoformat(timespec="minutes"),
        }
