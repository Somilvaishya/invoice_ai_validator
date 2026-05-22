# AI Invoice Validation & Verification App

A premium, production-ready AI Invoice Verification extension for ERPNext and Frappe v16. It validates supplier invoice PDFs and images field-by-field against ERP Purchase Invoices, utilizing the **Google Gemini API** (using the high-performance **`gemini-2.5-flash`** model on the **free tier**) for dynamic, cost-free semantic matching, automated ToDo generation, and workflow approvals.

---

## 🚀 Installation & Setup

### 1. Install the App in your Bench
From your bench root folder, run:
```bash
bench get-app invoice_ai_validator
bench --site local.test install-app invoice_ai_validator
```

### 2. Install the Google Gemini SDK
The app requires the official Google Generative AI Python package:
```bash
bench pip install google-generativeai
```

### 3. Run Database Migrations
Synchronize custom fields, DocTypes, and the default workflow:
```bash
bench --site local.test migrate
```

---

## 🔑 Configure Google Gemini API Key

Set your Google Gemini API Key (obtained for free from [Google AI Studio](https://aistudio.google.com/)) in your site configuration:
```bash
bench --site local.test set-config gemini_api_key "your-api-key"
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

### Validation Decision Tree & States
* **Score ≥ 98%**: `AUTO_APPROVE` (Invoice is automatically submitted and passed)
* **Score 75% - 97%**: `NEEDS_APPROVAL` (Submit blocked; transitions to state `Pending Higher Authority Approval`; assigns ToDo task to `Accounts Manager` role; sends email notification)
* **Score < 75%**: `REJECT` (Submit blocked; transitions to state `Rejected by AI`, requiring revision)

---

## 🔄 Programmatic Workflow Lifecycle

The workflow operates fully programmatically in the background without exposing manual outcome buttons to the user:

```text
                  [ Draft ] 
                      │ 
                      ▼ User clicks Submit (AI Validation Hook Runs)
                      │
        ┌─────────────┼─────────────┐
        ▼ (Score >= 98%)            ▼ (Score 75-97%)              ▼ (Score < 75%)
   [ Submitted ] ✅         [ Pending Higher Authority ]      [ Rejected by AI ]
                            [         Approval         ]              │
                                    │               │                 ▼
                                    ▼ (Approve)     ▼ (Reject)   User clicks [Revise]
                               [ Submitted ] ✅  [ Rejected by ]      ➔ Back to Draft
                                                 [  Authority  ]
                                                        │
                                                        ▼
                                                 User clicks [Revise]
                                                 ➔ Back to Draft
```

---

## 🛠️ Troubleshooting & Commands

### 1. Verification Test Command
To verify the API configuration and network connectivity, run this method in the bench console:
```python
from invoice_ai_validator.services.ai_service import test_ai_connection
print(test_ai_connection())
# Expected output: {"status": "success", "response": "OK"}
```

### 2. ValidationError: "No supplier invoice attachment found..."
* **Cause**: You tried submitting a Purchase Invoice without attaching a PDF or image file first.
* **Resolution**: Upload and attach the supplier invoice document via the Desk sidebar before submitting.

### 3. "AI Validation Failed..."
* **Cause**: Incorrect or missing `gemini_api_key` in site config, or network connectivity issues.
* **Resolution**: Ensure your internet connection is active and check your site config using:
  ```bash
  bench --site local.test show-config
  ```
