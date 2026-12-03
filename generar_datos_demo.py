"""
generar_datos_demo.py - completa el historial de precios con datos de
DEMOSTRACIÓN (ficticios) para que los gráficos y la matriz tengan fechas
antiguas y precios al día de hoy.

No modifica ningún precio capturado: solo agrega filas en las fechas que
faltan y las marca con is_demo = 1, así que se pueden borrar en cualquier
momento con --borrar.

Qué genera, por cada producto y tienda que ya existe en la base:
  - Hacia atrás (fechas antiguas): desde --desde hasta la primera captura
    real, solo si ese producto tiene poco historial real (menos de
    --min-historial días). Los televisores, que ya tienen más de dos meses
    capturados, no se tocan hacia atrás; la ferretería, sí.
  - Huecos: los días sin captura entre dos capturas reales repiten el
    último precio conocido.
  - Hacia adelante (datos actuales): desde la última captura hasta hoy,
    solo si ese producto seguía publicado al final de la captura de su
    categoría (no revive listados que ya habían desaparecido).

Cómo se mueven los precios: casi siempre estables, con cambios de precio
ocasionales (entre -6 % y +7 %), promociones de 3 a 9 días (entre 7 % y 20 %
de descuento, con el precio normal como precio de lista) y algunos días sin
stock. Los precios terminan en ,90 como en las tiendas.

Además crea importaciones ficticias (marcas importadas de ferretería, últimos
6 meses) y precios destacados en las webs de las tiendas (últimos 14 días),
para las pantallas Importaciones y Precios en webs.

También crea alertas de cambio de precio y de stock de los últimos 14 días
para las categorías de ferretería (no para televisores, que generarían
miles).

Uso (desde la carpeta del proyecto):
  python generar_datos_demo.py                     # 180 días atrás hasta hoy
  python generar_datos_demo.py --desde 2026-06-01  # otra fecha de inicio
  python generar_datos_demo.py --reset             # borra la demo anterior y la vuelve a generar
  python generar_datos_demo.py --borrar            # solo borra los datos de demostración

Se puede ejecutar todos los días: solo agrega las fechas que falten.
Antes de escribir respalda la base (precios.backup-demo-<fecha>.db).
"""

import argparse
import random
import shutil
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

from sqlalchemy import text

from app import create_app
from extensions import db

TV_CATEGORY = "TELEVISORES"
ACTIVE_WINDOW_DAYS = 14      # "seguía publicado" = capturado en los 14 días previos al final de su categoría
ALERT_DAYS = 14              # alertas demo de los últimos 14 días

COLUMNS = ("date, category_id, retail_id, brand_id, product_code, min_price, has_sales_rank, "
           "sales_rank, is_available, seller, list_price, card_price, listing_ref, name, ean, url, is_demo")


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--desde", type=date.fromisoformat, default=date.today() - timedelta(days=180),
                    help="primera fecha a completar (por defecto, 180 días antes de hoy)")
    ap.add_argument("--hasta", type=date.fromisoformat, default=date.today(),
                    help="última fecha a completar (por defecto, hoy)")
    ap.add_argument("--min-historial", type=int, default=30,
                    help="días reales a partir de los cuales no se completa hacia atrás (por defecto 30)")
    ap.add_argument("--reset", action="store_true", help="borra la demo anterior antes de generar")
    ap.add_argument("--borrar", action="store_true", help="solo borra los datos de demostración y termina")
    ap.add_argument("--sin-alertas", action="store_true", help="no crear alertas de demostración")
    ap.add_argument("--semilla", type=int, default=2026, help="semilla aleatoria (mismo valor = mismos datos)")
    return ap.parse_args(argv)


def backup_sqlite(app):
    uri = app.config["SQLALCHEMY_DATABASE_URI"]
    if not uri.startswith("sqlite:///"):
        return None
    path = Path(uri.replace("sqlite:///", "", 1))
    if not path.exists():
        return None
    dest = path.with_name(f"{path.stem}.backup-demo-{datetime.now():%Y%m%d_%H%M%S}{path.suffix}")
    shutil.copy2(path, dest)
    return dest


def store_price(value):
    """Precio con terminación de tienda: 1,234.90 / 38.90 / 4.50."""
    if value >= 10:
        return round(max(round(value) - 0.10, 9.90), 2)
    return round(max(round(value * 10) / 10, 0.50), 2)


def walk(rng, start_price, days):
    """Serie de `days` precios que parte de start_price.

    Devuelve tuplas (precio, precio_de_lista, disponible). El mismo modelo
    sirve hacia adelante y hacia atrás en el tiempo (se invierte al usarlo).
    """
    base = start_price
    promo_left, promo_factor = 0, 1.0
    out_left = 0
    series = []
    for _ in range(days):
        if rng.random() < 0.04:
            base *= rng.uniform(0.94, 1.07)
        if promo_left == 0 and rng.random() < 0.05:
            promo_left, promo_factor = rng.randint(3, 9), rng.uniform(0.80, 0.93)
        if out_left == 0 and rng.random() < 0.012:
            out_left = rng.randint(2, 6)
        price = store_price(base * (promo_factor if promo_left else 1.0))
        list_price = store_price(base) if promo_left and store_price(base) > price else None
        series.append((price, list_price, out_left == 0))
        if promo_left:
            promo_left -= 1
        if out_left:
            out_left -= 1
    return series


def load_existing(con):
    """Mejor fila por (producto, tienda, fecha): la más barata con stock."""
    rows = con.execute(text(f"""
        SELECT p.product_code, p.retail_id, p.date, p.min_price, p.is_available, p.is_demo,
               p.category_id, p.brand_id, p.seller, p.listing_ref, p.name, p.ean, p.url, c.code
        FROM price_entries p JOIN categories c ON c.id = p.category_id
        WHERE p.min_price > 0
    """)).fetchall()
    pairs = {}
    for r in rows:
        d = r[2] if isinstance(r[2], date) else date.fromisoformat(str(r[2])[:10])
        entry = pairs.setdefault((r[0], r[1]), {"by_date": {}, "real_days": set()})
        if not r[5]:
            entry["real_days"].add(d)
        current = entry["by_date"].get(d)
        rank = (r[4] is False or r[4] == 0, float(r[3]))     # con stock primero, luego más barato
        if current is None or rank < current["rank"]:
            entry["by_date"][d] = {"rank": rank, "price": float(r[3]), "category_id": r[6],
                                   "brand_id": r[7], "seller": r[8], "listing_ref": r[9], "name": r[10],
                                   "ean": r[11], "url": r[12], "category": r[13]}
    return pairs


def plan_pair(pair_key, entry, args, category_last_real, rng):
    """Filas nuevas para un (producto, tienda)."""
    by_date = entry["by_date"]
    days = sorted(by_date)
    first, last = days[0], days[-1]
    new = []

    def row(d, tpl, price, list_price, available):
        return {"date": d.isoformat(), "category_id": tpl["category_id"], "retail_id": pair_key[1],
                "brand_id": tpl["brand_id"], "product_code": pair_key[0], "min_price": price,
                "has_sales_rank": False, "sales_rank": None, "is_available": available,
                "seller": tpl["seller"], "list_price": list_price, "card_price": None,
                "listing_ref": tpl["listing_ref"], "name": tpl["name"], "ean": tpl["ean"],
                "url": tpl["url"], "is_demo": True}

    # 1. Hacia atrás: solo con poco historial real.
    if first > args.desde and len(entry["real_days"]) < args.min_historial:
        n = (first - args.desde).days
        tpl = by_date[first]
        series = walk(rng, tpl["price"], n)          # series[0] = día anterior a `first`
        for i, (price, lp, ok) in enumerate(series):
            new.append(row(first - timedelta(days=i + 1), tpl, price, lp, ok))

    # 2. Huecos entre capturas: se repite el último precio conocido.
    for a, b in zip(days, days[1:]):
        gap = (b - a).days
        if 1 < gap <= 31:
            tpl = by_date[a]
            for i in range(1, gap):
                d = a + timedelta(days=i)
                if args.desde <= d <= args.hasta:
                    new.append(row(d, tpl, tpl["price"], None, True))

    # 3. Hacia adelante: solo si seguía publicado al final de su categoría.
    cat_end = category_last_real.get(by_date[last]["category"])
    still_listed = cat_end and (cat_end - max(entry["real_days"] or {last})).days <= ACTIVE_WINDOW_DAYS
    if last < args.hasta and still_listed:
        n = (args.hasta - last).days
        tpl = by_date[last]
        for i, (price, lp, ok) in enumerate(walk(rng, tpl["price"], n)):
            new.append(row(last + timedelta(days=i + 1), tpl, price, lp, ok))

    return [r for r in new if args.desde.isoformat() <= r["date"] <= args.hasta.isoformat()]


def build_alerts(new_rows, pairs, tv_category_id, since):
    """Alertas de cambio de precio y de stock en las filas demo recientes (sin televisores)."""
    by_pair = {}
    for r in new_rows:
        if r["category_id"] == tv_category_id:
            continue
        by_pair.setdefault((r["product_code"], r["retail_id"]), []).append(r)
    alerts = []
    for key, rows in by_pair.items():
        known = {d.isoformat(): (v["price"], True) for d, v in pairs[key]["by_date"].items()}
        known.update({r["date"]: (r["min_price"], r["is_available"]) for r in rows})
        dates = sorted(known)
        for prev, cur in zip(dates, dates[1:]):
            if cur < since:
                continue
            (p0, a0), (p1, a1) = known[prev], known[cur]
            when = datetime.fromisoformat(cur) + timedelta(hours=7, minutes=(sum(map(ord, key[0] + cur)) % 50))
            if abs(p1 - p0) >= 0.01:
                alerts.append({"product_code": key[0], "retail_id": key[1], "alert_type": "price_change",
                               "previous_value": f"{p0:.2f}", "new_value": f"{p1:.2f}",
                               "created_at": when, "notified": False, "is_demo": True})
            if a0 != a1:
                alerts.append({"product_code": key[0], "retail_id": key[1], "alert_type": "stock_change",
                               "previous_value": "disponible" if a0 else "agotado",
                               "new_value": "disponible" if a1 else "agotado",
                               "created_at": when, "notified": False, "is_demo": True})
    return alerts


def _category_last_real(pairs):
    """Última fecha de captura REAL de cada categoría."""
    result = {}
    for entry in pairs.values():
        if entry["real_days"]:
            cat = next(iter(entry["by_date"].values()))["category"]
            end = max(entry["real_days"])
            result[cat] = max(result.get(cat, end), end)
    return result


def delete_demo(con):
    prices = con.execute(text("DELETE FROM price_entries WHERE is_demo = 1")).rowcount
    alerts = con.execute(text("DELETE FROM price_alerts WHERE is_demo = 1")).rowcount
    delete_extras(con)
    return prices, alerts


# ---------------------------------------------------------------------------
# Importaciones y precios destacados en las webs (pantallas Importaciones y
# Precios en webs). También ficticios y marcados con is_demo.
# ---------------------------------------------------------------------------

IMPORT_BRANDS = ("BOSCH", "STANLEY", "BTICINO", "FORTE")   # marcas importadas
DEMO_IMPORTERS = (
    "IMPORTADORA FERRETERA DEL PACIFICO S.A.C. (demo)",
    "DISTRIBUIDORA ANDINA DE HERRAMIENTAS S.A. (demo)",
    "COMERCIAL CONSTRUCTOR LIMA S.A.C. (demo)",
)
DEMO_HOMES = {"PROMART": "https://www.promart.pe/", "SODIMAC": "https://www.sodimac.com.pe/sodimac-pe/",
              "OECHSLE": "https://www.oechsle.pe/", "PLAZAVEA": "https://www.plazavea.com.pe/"}
HOME_DAYS = 14


def delete_extras(con):
    for table in ("import_records", "web_home_prices", "web_homes", "importers"):
        con.execute(text(f"DELETE FROM {table} WHERE is_demo = 1"))


def extras_missing(con):
    has_imports = con.execute(text("SELECT 1 FROM import_records WHERE is_demo = 1 LIMIT 1")).first()
    has_homes = con.execute(text("SELECT 1 FROM web_home_prices WHERE is_demo = 1 LIMIT 1")).first()
    return not (has_imports and has_homes)


def fill_extras(con, hasta, seed):
    """Crea importaciones de los últimos 6 meses y precios destacados en las
    webs de los últimos 14 días, a partir de los productos de ferretería."""
    if not extras_missing(con):
        return 0, 0
    delete_extras(con)
    rng = random.Random(f"{seed}|extras")
    tv = con.execute(text("SELECT id FROM categories WHERE code = :c"), {"c": TV_CATEGORY}).scalar()

    # Último precio conocido de cada producto de ferretería, con su nombre y marca.
    latest = con.execute(text("""
        SELECT p.product_code, p.category_id, p.brand_id, b.code AS brand, c.code AS category,
               MAX(p.name) AS name, AVG(p.min_price) AS price
        FROM price_entries p
        JOIN (SELECT product_code AS pc, MAX(date) AS last_date FROM price_entries
              WHERE category_id != :tv GROUP BY product_code) m
          ON m.pc = p.product_code AND m.last_date = p.date
        JOIN brands b ON b.id = p.brand_id
        JOIN categories c ON c.id = p.category_id
        WHERE p.category_id != :tv
        GROUP BY p.product_code, p.category_id, p.brand_id, b.code, c.code
    """), {"tv": tv or -1}).mappings().all()

    # Importaciones
    importer_ids = []
    for name in DEMO_IMPORTERS:
        con.execute(text("INSERT INTO importers (code, is_demo) VALUES (:c, 1)"), {"c": name})
        importer_ids.append(con.execute(text("SELECT id FROM importers WHERE code = :c"), {"c": name}).scalar())
    imported = [r for r in latest if r["brand"] in IMPORT_BRANDS]
    imports = []
    for r in imported:
        for _ in range(rng.randint(2, 4)):
            imports.append({
                "date": (hasta - timedelta(days=rng.randint(0, 180))).isoformat(),
                "category_id": r["category_id"], "brand_id": r["brand_id"], "product_code": r["product_code"],
                "importer_id": rng.choice(importer_ids),
                "description": f"{(r['name'] or r['product_code']).upper()}, {r['brand']}",
                "cost": round(float(r["price"]) * rng.uniform(0.38, 0.52), 4),   # costo unitario FOB en S/
                "quantity": rng.choice([24, 48, 60, 96, 120, 200, 240, 500]),
                "aduana_code": f"{rng.randint(118000, 118999)} | {rng.randint(1, 12)}",
                "feature1": r["category"][:40], "feature2": rng.choice(["CHINA", "BRASIL", "COLOMBIA", "MEXICO"]),
                "origin": r["category"][:120], "is_demo": True,
            })
    if imports:
        con.execute(text("INSERT INTO import_records (date, category_id, brand_id, product_code, importer_id, "
                         "description, cost, quantity, aduana_code, feature1, feature2, origin, is_demo) VALUES "
                         "(:date, :category_id, :brand_id, :product_code, :importer_id, :description, :cost, "
                         ":quantity, :aduana_code, :feature1, :feature2, :origin, :is_demo)"), imports)

    # Precios destacados en la página de inicio de cada tienda: productos en
    # promoción ese día (precio de lista mayor al precio de venta).
    retail_ids = dict(con.execute(text("SELECT code, id FROM retails")).fetchall())
    homes = []
    for code, url in DEMO_HOMES.items():
        if code in retail_ids:
            con.execute(text("INSERT INTO web_homes (country, retail_id, url, created_at, is_demo) "
                             "VALUES ('PE', :r, :u, :d, 1)"), {"r": retail_ids[code], "u": url, "d": hasta.isoformat()})
    since = (hasta - timedelta(days=HOME_DAYS)).isoformat()
    promos = con.execute(text("""
        SELECT p.date, p.retail_id, p.brand_id, p.name, p.product_code, c.code AS category,
               MIN(p.min_price) AS offer, MAX(p.list_price) AS normal
        FROM price_entries p JOIN categories c ON c.id = p.category_id
        JOIN retails r ON r.id = p.retail_id
        WHERE p.category_id != :tv AND p.date >= :since AND r.code IN ('PROMART','SODIMAC','OECHSLE','PLAZAVEA')
          AND p.list_price > p.min_price
        GROUP BY p.date, p.retail_id, p.brand_id, p.name, p.product_code, c.code
    """), {"tv": tv or -1, "since": since}).mappings().all()
    by_day = {}
    for r in promos:
        by_day.setdefault((r["date"], r["retail_id"]), []).append(r)
    for key in sorted(by_day):
        rows = sorted(by_day[key], key=lambda r: r["product_code"])
        for r in rng.sample(rows, min(len(rows), 6)):
            offer, normal = float(r["offer"]), float(r["normal"])
            homes.append({"date": str(r["date"])[:10], "retail_id": r["retail_id"], "brand_id": r["brand_id"],
                          "product": (r["name"] or r["product_code"])[:200], "actual": offer, "offer": offer,
                          "normal": normal, "discounts": f"{round((1 - offer / normal) * 100)}%",
                          "description": r["category"], "is_demo": True})
    if homes:
        con.execute(text("INSERT INTO web_home_prices (date, retail_id, brand_id, product, actual, offer, normal, "
                         "discounts, description, is_demo) VALUES (:date, :retail_id, :brand_id, :product, :actual, "
                         ":offer, :normal, :discounts, :description, :is_demo)"), homes)
    return len(imports), len(homes)


def main(argv=None):
    args = parse_args(argv)
    if args.desde > args.hasta:
        sys.exit("--desde no puede ser posterior a --hasta.")
    app = create_app()
    with app.app_context():
        with db.engine.connect() as con:
            has_demo = con.execute(text("SELECT 1 FROM price_entries WHERE is_demo = 1 LIMIT 1")).first()
            pairs_preview = None if (args.borrar or args.reset) else load_existing(con)
        if args.borrar and not has_demo:
            print("No hay datos de demostración que borrar.")
            return
        if pairs_preview is not None:
            last_real = _category_last_real(pairs_preview)
            missing = any(plan_pair(k, v, args, last_real,
                                    random.Random(f"{args.semilla}|{k[0]}|{k[1]}"))
                          for k, v in pairs_preview.items())
            if not missing:
                print("No faltaba ninguna fecha entre "
                      f"{args.desde:%d/%m/%Y} y {args.hasta:%d/%m/%Y}. Usa --reset para regenerar la demo.")
                with db.engine.begin() as con:
                    if extras_missing(con):
                        n_imp, n_home = fill_extras(con, args.hasta, args.semilla)
                        print(f"Importaciones de demostración: {n_imp} · precios destacados en webs: {n_home}")
                return

        backup = backup_sqlite(app)
        if backup:
            print(f"Respaldo: {backup.name}")

        with db.engine.begin() as con:
            if args.borrar or args.reset:
                prices, alerts = delete_demo(con)
                print(f"Borrados: {prices} precios y {alerts} alertas de demostración.")
                if args.borrar:
                    return

            pairs = load_existing(con)
            if not pairs:
                sys.exit("No hay precios en la base. Carga primero datos reales (cargar_ferreteria.py o import_capture.py).")

            category_last_real = _category_last_real(pairs)
            new_rows = []
            for key in sorted(pairs):
                rng = random.Random(f"{args.semilla}|{key[0]}|{key[1]}")
                new_rows.extend(plan_pair(key, pairs[key], args, category_last_real, rng))

            if new_rows:
                con.execute(text(f"INSERT INTO price_entries ({COLUMNS}) VALUES "
                                 "(:date, :category_id, :retail_id, :brand_id, :product_code, :min_price, "
                                 ":has_sales_rank, :sales_rank, :is_available, :seller, :list_price, :card_price, "
                                 ":listing_ref, :name, :ean, :url, :is_demo)"), new_rows)

            alerts = []
            if not args.sin_alertas and new_rows:
                tv = con.execute(text("SELECT id FROM categories WHERE code = :c"), {"c": TV_CATEGORY}).scalar()
                since = (args.hasta - timedelta(days=ALERT_DAYS)).isoformat()
                alerts = build_alerts(new_rows, pairs, tv, since)
                if alerts:
                    con.execute(text("INSERT INTO price_alerts (product_code, retail_id, alert_type, previous_value, "
                                     "new_value, created_at, notified, is_demo) VALUES (:product_code, :retail_id, "
                                     ":alert_type, :previous_value, :new_value, :created_at, :notified, :is_demo)"),
                                alerts)

            n_imp, n_home = fill_extras(con, args.hasta, args.semilla)

        by_cat = {}
        for r in new_rows:
            by_cat[r["category_id"]] = by_cat.get(r["category_id"], 0) + 1
        names = dict(db.session.execute(text("SELECT id, code FROM categories")).fetchall())
        print(f"Precios de demostración agregados: {len(new_rows)} "
              f"(del {args.desde:%d/%m/%Y} al {args.hasta:%d/%m/%Y}) · alertas: {len(alerts)}")
        for cat_id, n in sorted(by_cat.items(), key=lambda kv: -kv[1]):
            print(f"  {names.get(cat_id, cat_id)}: {n}")
        if n_imp or n_home:
            print(f"Importaciones de demostración: {n_imp} · precios destacados en webs: {n_home}")
        if not new_rows:
            print("No faltaba ninguna fecha. Usa --reset para regenerar la demo.")


if __name__ == "__main__":
    main()
