# -*- coding: utf-8 -*-
import frappe
from frappe import _
import json
from invoice_ai_validator.services.ai_service import (
    extract_invoice_attachment,
    build_erp_invoice_json,
    call_ai_validation
)


def validate_purchase_invoice(doc, method=None):
    """
    Triggered by the before_submit hook on Purchase Invoice.
    Skips validation if already validated. Extracts attachment, compiles ERP JSON,
    invokes Claude AI Validation, and processes results.
    """
    # Skip if already validated (avoid duplicate runs)
    if getattr(doc, "ai_validated", 0) == 1:
        return

    # Extract attached supplier invoice
    try:
        base64_data, media_type, file_bytes = extract_invoice_attachment(doc.name)
    except Exception as e:
        frappe.log_error(
            message=f"Attachment extraction failed: {str(e)}",
            title="AI Invoice Validation Extraction Failed"
        )
        frappe.throw(
            _("No supplier invoice attachment found. Please attach the supplier invoice PDF before submitting."),
            frappe.ValidationError
        )

    # Build ERP invoice JSON payload
    erp_json = build_erp_invoice_json(doc)

    # Invoke Claude Sonnet model for validation
    result = call_ai_validation(base64_data, media_type, erp_json, file_bytes)

    # Extract score, status, and summary
    score = result.get("match_score", 0.0)
    status = result.get("validation_status", "REJECT")
    summary = result.get("discrepancy_summary", "")
    field_results = result.get("field_results", {})
    risk_level = result.get("risk_level", "HIGH")

    # Update the Purchase Invoice document object fields
    doc.ai_match_score = score
    doc.ai_validation_status = status
    doc.ai_discrepancy_notes = summary
    doc.ai_validated = 1

    # Persist the field changes in the database directly
    frappe.db.set_value(
        "Purchase Invoice",
        doc.name,
        {
            "ai_match_score": score,
            "ai_validation_status": status,
            "ai_discrepancy_notes": summary,
            "ai_validated": 1
        },
        update_modified=True
    )

    # Create a new AI Invoice Validation Log entry
    log_doc = frappe.get_doc({
        "doctype": "AI Invoice Validation Log",
        "purchase_invoice": doc.name,
        "match_score": score,
        "validation_status": status,
        "discrepancy_summary": summary,
        "field_results": json.dumps(field_results),
        "risk_level": risk_level,
        "validated_on": frappe.utils.now_datetime(),
        "validated_by": frappe.session.user
    })
    log_doc.insert(ignore_permissions=True)

    # Handle the validation result according to rules
    handle_validation_result(doc, result)


def handle_validation_result(doc, result):
    score = result.get("match_score", 0)
    status = result.get("validation_status")
    summary = result.get("discrepancy_summary", "")

    if status == "AUTO_APPROVE":
        # Just allow submit to continue — do nothing, no workflow change needed
        frappe.msgprint(
            f"✅ AI Validation Passed! Match Score: {score}%. Invoice will be submitted.",
            title="AI Validation Success",
            indicator="green"
        )
        # Let the submit continue normally

    elif status == "NEEDS_APPROVAL":
        # Update workflow state in DB directly to bypass TimestampMismatchError on submit block
        frappe.db.set_value("Purchase Invoice", doc.name, "workflow_state", "Pending Higher Authority Approval", update_modified=True)
        doc.workflow_state = "Pending Higher Authority Approval"

        # Create ToDo for Accounts Manager
        submit_for_approval(doc, score, summary)

        # Commit to persist workflow state and ToDo before raising validation error
        frappe.db.commit()

        # Block the submit
        frappe.throw(
            f"⚠️ AI Match Score: {score}%. Discrepancies found.\n\n{summary}\n\nInvoice has been sent for higher authority approval.",
            frappe.ValidationError
        )

    elif status == "REJECT":
        # Update workflow state in DB directly to bypass TimestampMismatchError on submit block
        frappe.db.set_value("Purchase Invoice", doc.name, "workflow_state", "Rejected by AI", update_modified=True)
        doc.workflow_state = "Rejected by AI"

        # Commit to persist workflow state before raising validation error
        frappe.db.commit()

        # Block the submit completely
        frappe.throw(
            f"❌ AI Validation Failed! Match Score: {score}%.\n\nReason: {summary}\n\nPlease correct the Purchase Invoice and re-attach the correct supplier invoice.",
            frappe.ValidationError
        )


def submit_for_approval(doc, score, summary):
    """
    Creates a high priority ToDo and emails Accounts Manager users.
    """
    # Create ToDo for Accounts Manager role
    todo = frappe.get_doc({
        "doctype": "ToDo",
        "description": f"Purchase Invoice {doc.name} needs approval. AI Match Score: {score}%. Discrepancies: {summary}",
        "reference_type": "Purchase Invoice",
        "reference_name": doc.name,
        "priority": "High",
        "role": "Accounts Manager",
        "status": "Open"
    })
    todo.insert(ignore_permissions=True)

    # Fetch active Accounts Manager users
    users_with_role = frappe.get_all(
        "Has Role",
        filters={"role": "Accounts Manager"},
        pluck="parent"
    )

    if users_with_role:
        recipients = frappe.get_all(
            "User",
            filters={
                "name": ["in", users_with_role],
                "enabled": 1
            },
            pluck="name"
        )

        if recipients:
            from frappe.utils import validate_email_address
            valid_recipients = []
            for r in recipients:
                if r and "@" in r and validate_email_address(r, throw=False):
                    valid_recipients.append(r)

            if valid_recipients:
                frappe.sendmail(
                    recipients=valid_recipients,
                    subject=_(f"Purchase Invoice {doc.name} Requires AI Validation Approval"),
                    message=_(
                        "Purchase Invoice <b>{0}</b> requires your review and approval.<br><br>"
                        "<b>AI Match Score:</b> {1}%<br>"
                        "<b>Discrepancies:</b> {2}<br><br>"
                        "Please review the document and proceed with manual validation."
                    ).format(doc.name, score, summary)
                )


def create_workflow_states():
    """
    Ensure all custom Workflow States referenced in our Workflow exist in the database.
    """
    states = [
        {"name": "AI Validation Running", "style": "Primary"},
        {"name": "Pending Higher Authority Approval", "style": "Warning"},
        {"name": "Rejected by AI", "style": "Danger"},
        {"name": "Rejected by Authority", "style": "Danger"}
    ]
    for s in states:
        if not frappe.db.exists("Workflow State", s["name"]):
            doc = frappe.get_doc({
                "doctype": "Workflow State",
                "workflow_state_name": s["name"],
                "style": s["style"]
            })
            doc.insert(ignore_permissions=True)


def after_install():
    """
    Setup helper called after app installation.
    """
    create_workflow_states()
    sync_custom_fields()
    try:
        from invoice_ai_validator.setup import validate_api_key_configured
        validate_api_key_configured()
    except Exception:
        pass


def before_migrate():
    """
    Setup helper called before migrations start.
    Ensures all custom workflow states are registered before the Workflow fixture is imported.
    """
    create_workflow_states()


def after_migrate():
    """
    Setup helper called during migrations.
    """
    create_workflow_states()
    sync_custom_fields()


def sync_custom_fields():
    """
    Synchronizes custom fields from hooks.py to DB.
    """
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
    custom_fields = frappe.get_hooks("custom_fields")
    if custom_fields:
        create_custom_fields(custom_fields, ignore_validate=True)
