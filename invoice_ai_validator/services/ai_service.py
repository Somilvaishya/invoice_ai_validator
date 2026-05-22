import frappe
import json
import base64
from frappe import _
import google.generativeai as genai

def get_api_client():
    api_key = frappe.conf.get("gemini_api_key")
    if not api_key:
        frappe.throw("gemini_api_key is missing from site config.", frappe.ValidationError)
    genai.configure(api_key=api_key)
    return genai.GenerativeModel("gemini-2.5-flash")

import os

def extract_invoice_attachment(docname):
    # Get all attachments for this Purchase Invoice
    files = frappe.get_all(
        "File",
        filters={
            "attached_to_doctype": "Purchase Invoice",
            "attached_to_name": docname
        },
        fields=["file_url", "file_name", "is_private"]
    )

    if not files:
        frappe.throw(
            "No supplier invoice attachment found. Please attach the supplier invoice PDF or image before submitting.",
            frappe.ValidationError
        )

    # Pick first valid file (PDF or image)
    allowed_extensions = ["pdf", "png", "jpg", "jpeg", "webp"]
    selected_file = None
    for f in files:
        ext = f.file_name.lower().split(".")[-1]
        if ext in allowed_extensions:
            selected_file = f
            break

    if not selected_file:
        frappe.throw(
            "No valid attachment found. Please attach a PDF or image file (PNG, JPG, PDF).",
            frappe.ValidationError
        )

    # Resolve correct file path
    file_url = selected_file.file_url

    if selected_file.is_private:
        # Private file path: /private/files/filename
        file_path = frappe.get_site_path("private", "files", os.path.basename(file_url))
    else:
        # Public file path: /public/files/filename
        file_path = frappe.get_site_path("public", "files", os.path.basename(file_url))

    frappe.logger().info(f"Resolved file path: {file_path}")

    if not os.path.exists(file_path):
        frappe.throw(
            f"Attachment file not found on disk at: {file_path}. Please re-upload the attachment.",
            frappe.ValidationError
        )

    # Read file bytes
    with open(file_path, "rb") as f:
        file_bytes = f.read()

    # Set correct media type
    ext = selected_file.file_name.lower().split(".")[-1]
    media_type_map = {
        "pdf": "application/pdf",
        "png": "image/png",
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
        "webp": "image/webp"
    }
    media_type = media_type_map.get(ext, "image/jpeg")

    import base64
    base64_data = base64.b64encode(file_bytes).decode("utf-8")

    frappe.logger().info(f"Successfully read attachment: {selected_file.file_name}, size: {len(file_bytes)} bytes")

    return base64_data, media_type, file_bytes

def build_erp_invoice_json(doc):
    return json.dumps({
        "supplier_name": doc.supplier_name,
        "invoice_number": doc.bill_no,
        "invoice_date": str(doc.bill_date),
        "currency": doc.currency,
        "items": [
            {
                "item_name": item.item_name,
                "qty": item.qty,
                "rate": item.rate,
                "amount": item.amount
            } for item in doc.items
        ],
        "total": doc.total,
        "tax_amount": doc.total_taxes_and_charges,
        "grand_total": doc.grand_total
    }, indent=2)

def call_ai_validation(base64_data, media_type, erp_invoice_json, file_bytes):
    try:
        model = get_api_client()

        SYSTEM_PROMPT = """You are a financial document validation agent embedded in an ERP system.
Compare the Supplier Invoice (attached image/PDF) against the ERP Purchase Invoice JSON.
Extract all fields from the supplier invoice and compare field-by-field.
Return ONLY a valid JSON object, no explanation, no markdown, no code fences.

Fields to compare: supplier_name, invoice_number, invoice_date, line_items, tax_amount, total_amount, currency

Scoring weights: total_amount=30, line_items=25, supplier_name=15, invoice_number=15, invoice_date=10, tax_amount=5

Matching rules:
- Names match if semantically equivalent (ABC Pvt Ltd = ABC Private Limited)
- Amounts match if within 0.5% tolerance
- Dates match regardless of format

Return this exact JSON structure:
{
  "match_score": 92.5,
  "validation_status": "NEEDS_APPROVAL",
  "field_results": {
    "supplier_name": {"matched": true, "supplier_value": "", "erp_value": "", "score": 15},
    "invoice_number": {"matched": true, "supplier_value": "", "erp_value": "", "score": 15},
    "invoice_date": {"matched": true, "supplier_value": "", "erp_value": "", "score": 10},
    "total_amount": {"matched": false, "supplier_value": 0, "erp_value": 0, "score": 0},
    "tax_amount": {"matched": true, "supplier_value": 0, "erp_value": 0, "score": 5},
    "line_items": {"matched": true, "discrepancies": [], "score": 25}
  },
  "discrepancy_summary": "",
  "recommendation": "",
  "risk_level": "LOW"
}

validation_status rules: match_score >= 98 = AUTO_APPROVE, 75-97 = NEEDS_APPROVAL, below 75 = REJECT"""

        # Prepare file part for Gemini
        file_part = {
            "mime_type": media_type,
            "data": file_bytes
        }

        response = model.generate_content([
            SYSTEM_PROMPT,
            f"ERP Purchase Invoice Data:\n{erp_invoice_json}\n\nCompare with the attached supplier invoice:",
            file_part
        ])

        raw = response.text.strip()
        raw = raw.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        return json.loads(raw)

    except Exception as e:
        frappe.log_error(
            title="AI Invoice Validation Error",
            message=frappe.get_traceback()
        )
        frappe.throw(f"AI Validation Failed: {str(e)}", frappe.ValidationError)

@frappe.whitelist()
def test_ai_connection():
    try:
        api_key = frappe.conf.get("gemini_api_key")
        if not api_key:
            return {"status": "error", "message": "gemini_api_key not set in site config"}
        genai.configure(api_key=api_key)
        model = genai.GenerativeModel("gemini-2.5-flash")
        response = model.generate_content("Say OK")
        return {"status": "success", "response": response.text}
    except Exception as e:
        return {"status": "error", "message": str(e)}
