# Cómo trabajamos con Git — Vigía (Grupo 7)

Todo el código vive en un solo repositorio y una sola cuenta:
`galleta97/WS-Proyect`. Nadie sube cambios directo a `main`: cada cambio va en
su propia rama y entra por **pull request**.

## Ramas

| Rama | Para qué sirve |
|---|---|
| `main` | Versión estable: siempre arranca sin errores. Es la que se presenta. |
| `v01` | Integración: aquí llegan los pull request de cada tema y se prueba. |
| `feat-<tema>` | Un cambio concreto, por ejemplo `feat-reportes` o `feat-inventario`. |

Flujo: `feat-<tema>` → pull request → `v01` → pruebas → pull request → `main`.

Si algo se rompe en `v01`, `main` sigue funcionando y se puede volver atrás.

---

## 1. Preparar el repositorio (una sola vez)

```powershell
git clone https://github.com/galleta97/WS-Proyect.git
cd WS-Proyect
git checkout -b v01
git push -u origin v01
```

En GitHub: **Settings → Branches → Add branch protection rule** para `main` y
marca *Require a pull request before merging*. Así `main` solo cambia por
pull request.

---

## 2. Cada cambio en su rama

```powershell
# 1. Partir de la última versión de v01
git checkout v01
git pull
git checkout -b feat-<tema>

# 2. Trabajar, probar con  py app.py  y guardar
git add -A
git commit -m "Describe en una línea qué cambiaste"

# 3. Subir la rama
git push -u origin feat-<tema>
```

4. En GitHub aparece **Compare & pull request**. Revisa que diga
   `base: v01` ← `compare: feat-<tema>`.
5. Escribe qué cambiaste y cómo probarlo, y pulsa **Create pull request**.
6. Revisa los archivos del pull request y pulsa **Merge pull request**.

---

## 3. Pasar `v01` a `main`

1. Prueba `v01`:

```powershell
git checkout v01
git pull
py -m pip install -r requirements.txt
py app.py
```

2. Si todo funciona, en GitHub crea un pull request `base: main` ← `compare: v01`
   y haz merge.
3. Si un merge salió mal, entra a ese pull request y pulsa **Revert**.

---

## Buenas prácticas

- Un pull request por tema; mejor pequeño que gigante.
- Mensajes de commit en español, en presente: “Agrega reporte de reposición”.
- No subir `precios.db`, `.env`, `venv/` ni `__pycache__/` (ya están en `.gitignore`).
- Antes de abrir el pull request: `py app.py` arranca y la pantalla que tocaste funciona.

## Ramas de este proyecto

| Rama | Contenido |
|---|---|
| `feat-datos-demo` | Historial de precios de demostración y datos del inventario |
| `feat-inventario` | Gestor de stock: productos, proveedores, movimientos y kardex |
| `feat-reportes` | Pantalla Reportes: Excel, PDF y envío por correo |
| `feat-docs` | README y esta guía |
