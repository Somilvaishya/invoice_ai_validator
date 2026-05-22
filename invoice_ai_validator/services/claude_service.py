# -*- coding: utf-8 -*-
import frappe
from frappe import _
import base64
import os
import mimetypes
import json
import requests


def extract_invoice_data_from_attachment(docname):
    """
    Fetches the Purchase Invoice document and gets the first attached PDF or image file.
    Reads it from the filesystem and converts it to base64.
    Returns: (base64_data, media_type)
    """
    # Fetch the Purchase Invoice to verify it exists
    if not frappe.db.exists("Purchase Invoice", docname):
        frappe.throw(_("Purchase Invoice {0} not found").format(docname))

    # Find the first attached file
    files = frappe.get_all(
        "File",
        filters={
            "attached_to_doctype": "Purchase Invoice",
            "attached_to_name": docname
        },
        fields=["file_url", "is_private", "file_name"],
        order_by="creation asc",
        limit=1
    )

    if not files:
        frappe.throw(_("No attached file found for Purchase Invoice {0}").format(docname))

    file_url = files[0].file_url
    is_private = files[0].is_private
    file_name = files[0].file_name

    # Parse filename from URL
    filename = file_url.split("/")[-1]

    # Resolve local filesystem path
    if file_url.startswith("/private/"):
        file_path = frappe.get_site_path("private", "files", filename)
    elif file_url.startswith("/files/"):
        file_path = frappe.get_site_path("public", "files", filename)
    else:
        # Fallback using is_private
        if is_private:
            file_path = frappe.get_site_path("private", "files", filename)
        else:
            file_path = frappe.get_site_path("public", "files", filename)

    # Check and decode URL characters if not found directly
    if not os.path.exists(file_path):
        from urllib.parse import unquote
        filename_decoded = unquote(filename)
        if file_url.startswith("/private/"):
            file_path = frappe.get_site_path("private", "files", filename_decoded)
        else:
            file_path = frappe.get_site_path("public", "files", filename_decoded)

    if not os.path.exists(file_path):
        frappe.throw(_("Attached file does not exist on disk: {0}").format(file_path))

    # Determine MIME media type
    media_type, _ = mimetypes.guess_type(file_path)
    if not media_type:
        if file_path.lower().endswith(".pdf"):
            media_type = "application/pdf"
        elif file_path.lower().endswith(".png"):
            media_type = "image/png"
        elif file_path.lower().endswith(".jpg") or file_path.lower().endswith(".jpeg"):
            media_type = "image/jpeg"
        else:
            media_type = "application/octet-stream"

    # Read file and encode to base64
    with open(file_path, "rb") as f:
        file_content = f.read()

    base64_data = base64.b64encode(file_content).decode("utf-8")

    return base64_data, media_type


def build_erp_invoice_json(doc):
    """
    Extracts key fields and line items from ERP Purchase Invoice for comparison.
    """
    if isinstance(doc, str):
        doc = frappe.get_doc("Purchase Invoice", doc)

    return {
        "supplier_name": doc.supplier_name or doc.supplier,
        "bill_no": doc.bill_no,
        "bill_date": str(doc.bill_date) if doc.bill_date else "",
        "currency": doc.currency,
        "items": [
            {
                "item_name": item.item_name or item.item_code,
                "qty": float(item.qty or 0),
                "rate": float(item.rate or 0),
                "amount": float(item.amount or 0)
            }
            for item in doc.items
        ],
        "total": float(doc.total or 0),
        "total_taxes_and_charges": float(doc.total_taxes_and_charges or 0),
        "grand_total": float(doc.grand_total or 0)
    }


def call_claude_validation(base64_data, media_type, erp_invoice_json):
    """
    Calls Anthropic's Claude API to perform a field-by-field validation.
    """
    api_key = frappe.conf.get("anthropic_api_key")
    if not api_key:
        frappe.throw(_("Anthropic API key not configured in site config. Please set 'anthropic_api_key'."))

    url = "https://api.anthropic.com/v1/messages"
    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json"
    }

    # Setup Claude content block
    content_blocks = []
    
    # Decide block type based on media type
    if media_type == "application/pdf":
        content_blocks.append({
            "type": "document",
            "source": {
                "type": "base64",
                "media_type": "application/pdf",
                "data": base64_data
            }
        })
    elif media_type.startswith("image/"):
        content_blocks.append({
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": media_type,
                "data": base64_data
            }
        })
    else:
        # Fallback to document
        content_blocks.append({
            "type": "document",
            "source": {
                "type": "base64",
                "media_type": media_type,
                "data": base64_data
            }
        })

    # Append the ERP JSON
    content_blocks.append({
        "type": "text",
        "text": f"ERP Purchase Invoice JSON:\n{json.dumps(erp_invoice_json, indent=2)}"
    })

    # Exact system prompt as requested
    system_prompt = (
        "You are a financial document validation agent embedded in an ERP system. "
        "Compare the Supplier Invoice (attached image/PDF) against the ERP Purchase Invoice JSON. "
        "Extract all fields from the supplier invoice and compare field-by-field. "
        "Return ONLY a valid JSON object, no explanation, no markdown.\n\n"
        "Fields to compare: supplier_name, invoice_number, invoice_date, line_items (description, qty, unit_price, amount), subtotal, tax_amount, total_amount, currency\n\n"
        "Scoring weights: total_amount=30, line_items=25, supplier_name=15, invoice_number=15, invoice_date=10, tax_amount=5\n\n"
        "Matching rules:\n"
        "- Names match if semantically equivalent\n"
        "- Amounts match if within \u00b10.5% tolerance\n"
        "- Dates match regardless of format\n\n"
        "Return this exact JSON:\n"
        "{\n"
        "  \"match_score\": 92.5,\n"
        "  \"validation_status\": \"NEEDS_APPROVAL\",\n"
        "  \"field_results\": {\n"
        "    \"supplier_name\": {\"matched\": true, \"supplier_value\": \"\", \"erp_value\": \"\", \"score\": 15},\n"
        "    \"invoice_number\": {\"matched\": true, \"supplier_value\": \"\", \"erp_value\": \"\", \"score\": 15},\n"
        "    \"invoice_date\": {\"matched\": true, \"supplier_value\": \"\", \"erp_value\": \"\", \"score\": 10},\n"
        "    \"total_amount\": {\"matched\": false, \"supplier_value\": 0, \"erp_value\": 0, \"score\": 0},\n"
        "    \"tax_amount\": {\"matched\": true, \"supplier_value\": 0, \"erp_value\": 0, \"score\": 5},\n"
        "    \"line_items\": {\"matched\": true, \"discrepancies\": [], \"score\": 25}\n"
        "  },\n"
        "  \"discrepancy_summary\": \"\",\n"
        "  \"recommendation\": \"\",\n"
        "  \"risk_level\": \"LOW\"\n"
        "}\n\n"
        "validation_status rules: match_score >= 98 = AUTO_APPROVE, 75-97 = NEEDS_APPROVAL, below 75 = REJECT"
    )

    payload = {
        "model": "claude-sonnet-4-20250514",
        "max_tokens": 4000,
        "system": system_prompt,
        "messages": [
            {
                "role": "user",
                "content": content_blocks
            }
        ]
    }

    try:
        response = requests.post(url, headers=headers, json=payload, timeout=60)
        if response.status_code != 200:
            frappe.log_error(
                message=f"Claude API failed with status {response.status_code}: {response.text}",
                title="Claude API Validation Error"
            )
            frappe.throw(
                _("AI Validation Service unavailable. Please try again or contact admin."),
                frappe.ValidationError
            )

        result = response.json()
        text_response = result["content"][0]["text"].strip()

        # Strip markdown if returned
        if text_response.startswith("```json"):
            text_response = text_response.split("```json")[1].split("```")[0].strip()
        elif text_response.startswith("```"):
            text_response = text_response.split("```")[1].split("```")[0].strip()

        parsed_json = json.loads(text_response)
        return parsed_json

    except Exception as e:
        frappe.log_error(
            message=f"Error in Claude Invoice Validation API call: {str(e)}",
            title="Claude API Exception"
        )
        frappe.throw(
            _("AI Validation Service unavailable. Please try again or contact admin."),
            frappe.ValidationError
        )
