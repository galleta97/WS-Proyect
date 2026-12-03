"""
Endpoints de la pantalla Reportes.

  GET  /api/reports                      -> catálogo de reportes
  GET  /api/reports/<tipo>               -> vista previa (JSON)
  GET  /api/reports/<tipo>.xlsx | .pdf   -> descarga
  POST /api/reports/<tipo>/send          -> envía el archivo por correo (solo JSON)
"""

from flask import Blueprint, Response, jsonify, request
from flask_login import current_user, login_required

from reports import REPORTS, ReportError, build_report, filename, preview_json, send_report, smtp_configured, to_pdf, to_xlsx

reports_api_bp = Blueprint("reports_api", __name__, url_prefix="/api/reports")

MIMETYPES = {"xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
             "pdf": "application/pdf"}


def _build(kind):
    return build_report(kind, request.args.get("desde"), request.args.get("hasta"))


@reports_api_bp.route("")
@login_required
def catalog():
    return jsonify({
        "reports": [{"key": k, "title": v["title"], "description": v["description"],
                     "dated": bool(v.get("dated"))} for k, v in REPORTS.items()],
        "emailEnabled": smtp_configured(),
        "defaultEmail": current_user.email,
    })


@reports_api_bp.route("/<kind>")
@login_required
def preview(kind):
    try:
        return jsonify(preview_json(_build(kind)))
    except ReportError as e:
        return jsonify({"error": str(e)}), 400


@reports_api_bp.route("/<kind>.<fmt>")
@login_required
def download(kind, fmt):
    if fmt not in MIMETYPES:
        return jsonify({"error": "Formato no válido (xlsx o pdf)."}), 404
    try:
        report = _build(kind)
    except ReportError as e:
        return jsonify({"error": str(e)}), 400
    content = to_xlsx(report) if fmt == "xlsx" else to_pdf(report)
    return Response(content, mimetype=MIMETYPES[fmt], headers={
        "Content-Disposition": f'attachment; filename="{filename(report, fmt)}"',
    })


@reports_api_bp.route("/<kind>/send", methods=["POST"])
@login_required
def send(kind):
    if not request.is_json:
        return jsonify({"error": "Se esperaba JSON."}), 415
    body = request.get_json(silent=True) or {}
    try:
        report = build_report(kind, body.get("desde"), body.get("hasta"))
        send_report(report, body.get("format"), body.get("to"), current_user.name)
    except ReportError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify({"ok": True, "message": f"Reporte enviado a {body.get('to').strip()}."})
