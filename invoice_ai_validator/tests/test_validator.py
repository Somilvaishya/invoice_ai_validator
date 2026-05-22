# -*- coding: utf-8 -*-
import frappe
import unittest
from unittest.mock import patch


class TestAIInvoiceValidator(unittest.TestCase):
    def setUp(self):
        # Establish a test site context
        frappe.db.begin()
        
        # Dynamically fetch existing master records from the database
        companies = frappe.get_all("Company", pluck="name")
        self.company = companies[0] if companies else "PURAN CHAND & SONS"

        suppliers = frappe.get_all("Supplier", pluck="name", limit=1)
        self.supplier = suppliers[0] if suppliers else "A TO Z Engineering Works"

        items = frappe.get_all("Item", pluck="name", limit=1)
        self.item = items[0] if items else "SE--00001"

    def tearDown(self):
        frappe.db.rollback()

    def create_purchase_invoice(self):
        """
        Creates a draft Purchase Invoice using valid database accounts and a valid fiscal year date.
        """
        # Fetch a valid non-group account for the chosen company
        expense_account = frappe.db.get_value(
            "Account",
            {"company": self.company, "root_type": "Expense", "is_group": 0},
            "name"
        )
        if not expense_account:
            # Fallback to any active account for the company
            expense_account = frappe.db.get_value(
                "Account",
                {"company": self.company, "is_group": 0},
                "name"
            )

        # Fetch mandatory Cost Center
        cost_center = frappe.db.get_value("Cost Center", {"company": self.company, "is_group": 0}, "name")

        # Fetch mandatory Item Tax Template
        item_tax_template = frappe.db.get_value("Item Tax Template", {}, "name")

        # Set transaction dates to a valid active fiscal year date in the database (2025-12-15)
        test_date = "2025-12-15"

        pi = frappe.get_doc({
            "doctype": "Purchase Invoice",
            "company": self.company,
            "supplier": self.supplier,
            "bill_no": "BILL-1001",
            "bill_date": test_date,
            "posting_date": test_date,
            "posting_time": "12:00:00",
            "set_posting_time": 1,
            "cost_center": cost_center,
            "currency": "INR",
            "items": [
                {
                    "item_code": self.item,
                    "qty": 5,
                    "rate": 100.0,
                    "expense_account": expense_account,
                    "cost_center": cost_center,
                    "item_tax_template": item_tax_template
                }
            ]
        })
        pi.insert(ignore_permissions=True)
        return pi

    @patch('invoice_ai_validator.services.validator.call_claude_validation')
    @patch('invoice_ai_validator.services.validator.extract_invoice_data_from_attachment')
    def test_auto_approve_case(self, mock_extract, mock_call):
        """
        Claude returns a high match score (99.0) -> validation status is AUTO_APPROVE.
        Assert that the document submits successfully.
        """
        mock_extract.return_value = ("dummy_base64_data", "application/pdf")
        mock_call.return_value = {
            "match_score": 99.0,
            "validation_status": "AUTO_APPROVE",
            "discrepancy_summary": "All fields match perfectly.",
            "field_results": {
                "supplier_name": {"matched": True, "supplier_value": self.supplier, "erp_value": self.supplier, "score": 15},
                "invoice_number": {"matched": True, "supplier_value": "BILL-1001", "erp_value": "BILL-1001", "score": 15}
            },
            "recommendation": "Submit invoice.",
            "risk_level": "LOW"
        }

        pi = self.create_purchase_invoice()
        pi.submit()

        self.assertEqual(pi.docstatus, 1)
        self.assertEqual(pi.ai_validation_status, "AUTO_APPROVE")
        self.assertEqual(pi.ai_match_score, 99.0)
        self.assertEqual(pi.ai_validated, 1)

    @patch('invoice_ai_validator.services.validator.call_claude_validation')
    @patch('invoice_ai_validator.services.validator.extract_invoice_data_from_attachment')
    def test_needs_approval_case(self, mock_extract, mock_call):
        """
        Claude returns an intermediate score (85.0) -> validation status is NEEDS_APPROVAL.
        Assert that submission is blocked (rolls back) and a ToDo task is assigned to Accounts Manager.
        """
        mock_extract.return_value = ("dummy_base64_data", "application/pdf")
        mock_call.return_value = {
            "match_score": 85.0,
            "validation_status": "NEEDS_APPROVAL",
            "discrepancy_summary": "Minor amount tolerance difference.",
            "field_results": {},
            "recommendation": "Manual check recommended.",
            "risk_level": "MEDIUM"
        }

        pi = self.create_purchase_invoice()

        with self.assertRaises(frappe.ValidationError):
            pi.submit()

        # Retrieve the ToDo that should have been committed
        todo_exists = frappe.db.exists("ToDo", {
            "reference_type": "Purchase Invoice",
            "reference_name": pi.name,
            "role": "Accounts Manager"
        })
        self.assertTrue(todo_exists)

        # Confirm fields persist on Purchase Invoice despite submit failure rollback
        status = frappe.db.get_value("Purchase Invoice", pi.name, "ai_validation_status")
        self.assertEqual(status, "NEEDS_APPROVAL")

    @patch('invoice_ai_validator.services.validator.call_claude_validation')
    @patch('invoice_ai_validator.services.validator.extract_invoice_data_from_attachment')
    def test_reject_case(self, mock_extract, mock_call):
        """
        Claude returns a low match score (60.0) -> validation status is REJECT.
        Assert that submission is blocked (ValidationError).
        """
        mock_extract.return_value = ("dummy_base64_data", "application/pdf")
        mock_call.return_value = {
            "match_score": 60.0,
            "validation_status": "REJECT",
            "discrepancy_summary": "Supplier invoice mismatch, wrong item quantities.",
            "field_results": {},
            "recommendation": "Reject immediately.",
            "risk_level": "HIGH"
        }

        pi = self.create_purchase_invoice()

        with self.assertRaises(frappe.ValidationError):
            pi.submit()

        # Confirm fields persist on Purchase Invoice
        status = frappe.db.get_value("Purchase Invoice", pi.name, "ai_validation_status")
        score = frappe.db.get_value("Purchase Invoice", pi.name, "ai_match_score")
        self.assertEqual(status, "REJECT")
        self.assertEqual(score, 60.0)

    @patch('invoice_ai_validator.services.validator.call_claude_validation')
    def test_no_attachment_case(self, mock_call):
        """
        No supplier attachment is uploaded -> ValidationError must be thrown to halt submission.
        """
        pi = self.create_purchase_invoice()

        with self.assertRaises(frappe.ValidationError):
            pi.submit()
