# AI Invoice Validation & Verification App

A premium, production-ready AI Invoice Verification extension for ERPNext and Frappe v16. It validates supplier invoice PDFs and images field-by-field against ERP Purchase Invoices, applying dynamic semantic scoring weights to automatically handle validation logs, approvals, and high-priority ToDos.

---

## 🚀 Installation & Setup

### 1. Install the App in your Bench
From your bench root folder, run:
```bash
bench get-app invoice_ai_validator
bench --site local.test install-app invoice_ai_validator
```

### 2. Run Database Migrations
Synchronize custom fields, DocTypes, and the default workflow:
```bash
bench --site local.test migrate
```

---

## 🔑 Configure Anthropic API Key

The application utilizes Claude Sonnet 4 (`claude-sonnet-4-20250514`) for high-fidelity OCR comparison. Set the secret key using the standard bench command:
```bash
bench --site local.test set-config anthropic_api_key "your-api-key"
```
---

## 📊 AI Scoring & Matching Engine

The validation engine performs field-by-field comparisons using the following semantic matching rules and weights:

| Field Name | Description | Scoring Weight | Match Tolerances |
| :--- | :--- | :---: | :--- |
| **total_amount** | Comparison of the Grand Total | **30** | Match if within ±0.5% tolerance |
| **line_items** | Comparison of item names, quantities, and rates | **25** | Exact quantity and item name mapping |
| **supplier_name**| Supplier identity comparison | **15** | Match if semantically equivalent |
| **invoice_number**| Supplier bill reference number | **15** | String equivalency match |
| **invoice_date** | Date of the invoice issued | **10** | Date format agnostic match |
| **tax_amount** | Comparison of tax totals | **5** | Match if within ±0.5% tolerance |

### Validation Decision Tree
* **Score ≥ 98%**: `AUTO_APPROVE` (Invoice is automatically submitted and passed)
* **Score 75% - 97%**: `NEEDS_APPROVAL` (Submit blocked; transitions to Approval Workflow; assigns ToDo task to `Accounts Manager` role; sends email notification)
* **Score < 75%**: `REJECT` (Submit blocked; document is rejected, requiring revision)

---

## 🔄 Workflow Diagram

```text
       [ User Submits Invoice ]
                  │
                  ▼
      ┌─────────────────────────┐
      │   AI Validation Hook    │
      └───────────┬─────────────┘
                  │
                  ├───────────────────────────────┐
                  ▼ (Score >= 98%)                ▼ (Score 75% - 97%)
          ┌───────────────┐               ┌───────────────┐
          │ AUTO_APPROVE  │               │NEEDS_APPROVAL │
          └───────┬───────┘               └───────┬───────┘
                  │                               │
                  │                               ▼
                  │                    Assign ToDo to "Accounts Manager"
                  │                    Send Email Notification
                  │                    Cancel submit -> Wait for approval
                  │                               │
                  │              ┌────────────────┴────────────────┐
                  │              ▼ (Approve)                       ▼ (Reject)
                  │      ┌───────────────┐                 ┌───────────────┐
                  ▼      │   Submitted   │                 │  Rejected by  │
         ┌──────────────┐│ (doc_status=1)│                 │   Authority   │
         │  Submitted   │└───────────────┘                 └───────┬───────┘
         │ (doc_status=1)│                                         │
         └───────────────┘                                         ▼
                                                             [ User Revises ]
                                                                   │
                                                                   ▼
                                                             Back to Draft
```

---

## 🛠️ Troubleshooting

### 1. ValidationError: "No supplier invoice attachment found..."
* **Cause**: You tried submitting a Purchase Invoice without attaching a PDF or image file first.
* **Resolution**: Upload and attach the supplier invoice document via the Desk sidebar before submitting.

### 2. "AI Validation Service unavailable..."
* **Cause**: Network failure or incorrect Anthropic API Key.
* **Resolution**: Verify that your server has internet access and your key is correctly registered by running:
  ```bash
  bench --site local.test show-config
  ```
# invoice_ai_validator
