# Cómo trabajamos con Git — Vigía (Grupo 7)

Reglas del curso: un integrante es el **responsable del código** (dueño del
repositorio `galleta97/WS-Proyect`). Los demás hacen **fork**, trabajan en
una rama propia y entregan sus cambios con **pull request**.

## Ramas del repositorio principal

| Rama | Para qué sirve | Quién escribe |
|---|---|---|
| `main` | Versión estable: siempre arranca sin errores. Es la que se presenta. | Solo el responsable, con un merge desde `v01` |
| `v01` | Integración: aquí llegan los pull request de todos y se prueba. | Pull request de los integrantes |
| `feat-<tema>` | Cambios de una persona (en su fork), por ejemplo `feat-reportes`. | Cada integrante |

Flujo: `feat-...` (fork) → pull request → `v01` → pruebas → merge → `main`.

---

## 1. Responsable del código (una sola vez)

```powershell
git clone https://github.com/galleta97/WS-Proyect.git
cd WS-Proyect
git checkout -b v01
git push -u origin v01
```

En GitHub: **Settings → Branches → Add branch protection rule** para `main`:
marcar *Require a pull request before merging*. Así nadie sube directo a `main`.

---

## 2. Cada integrante (una sola vez)

1. Entra a https://github.com/galleta97/WS-Proyect y pulsa **Fork**.
2. Clona **tu** fork y conecta el repositorio original como `upstream`:

```powershell
git clone https://github.com/<tu-usuario>/WS-Proyect.git
cd WS-Proyect
git remote add upstream https://github.com/galleta97/WS-Proyect.git
git fetch upstream
```

3. Configura tu nombre y correo (los mismos de tu cuenta de GitHub):

```powershell
git config user.name  "Tu Nombre"
git config user.email "tu-correo@ejemplo.com"
```

---

## 3. Cada vez que hagas un cambio

```powershell
# 1. Partir de la última versión de v01
git checkout -b feat-<tema> upstream/v01

# 2. Trabajar, probar con  py app.py  y guardar
git add -A
git commit -m "Describe en una línea qué cambiaste"

# 3. Subir la rama a tu fork
git push -u origin feat-<tema>
```

4. En GitHub aparece **Compare & pull request**. Revisa que diga:
   `base repository: galleta97/WS-Proyect` · `base: v01` ←
   `head repository: <tu-usuario>/WS-Proyect` · `compare: feat-<tema>`.
5. Escribe qué cambiaste y cómo probarlo, y pulsa **Create pull request**.

Para el siguiente cambio, actualiza primero y crea otra rama:

```powershell
git fetch upstream
git checkout -b feat-<otro-tema> upstream/v01
```

---

## 4. El responsable revisa e integra

1. En **Pull requests**: revisa los archivos, comenta si algo falla y pulsa
   **Merge pull request** (hacia `v01`).
2. Prueba `v01` en su PC:

```powershell
git checkout v01
git pull
py -m pip install -r requirements.txt
py app.py
```

3. Si todo funciona, pasa `v01` a `main` con un pull request
   (`base: main` ← `compare: v01`) y haz merge.
4. Si algo se rompe en `v01`, `main` sigue funcionando. Para deshacer un
   merge malo: en el pull request pulsa **Revert**.

---

## Buenas prácticas del grupo

- Un pull request por tema; mejor pequeño que gigante.
- Mensajes de commit en español, en presente: “Agrega reporte de reposición”.
- No subir `precios.db`, `.env`, `venv/` ni `__pycache__/` (ya están en `.gitignore`).
- Antes de abrir el pull request: `py app.py` arranca y la pantalla que tocaste funciona.

## Ideas de aporte por integrante

| Integrante | Rama sugerida | Aporte |
|---|---|---|
| Responsable | `feat-reportes` | Pantalla Reportes (Excel, PDF, correo) |
| Integrante 2 | `feat-inventario` | Mejoras del gestor de stock y kardex |
| Integrante 3 | `feat-alertas` | Alertas de precio y notificaciones |
| Integrante 4 | `feat-docs` | README, manual de usuario y capturas |
