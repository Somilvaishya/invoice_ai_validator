# -*- coding: utf-8 -*-
from frappe import _

def get_data():
    return [
        {
            "module_name": "AI Invoice Validation",
            "category": "Modules",
            "label": _("AI Validation"),
            "color": "#1abc9c",
            "icon": "octicon octicon-checklist",
            "type": "module",
            "description": _("AI Invoice Validation Monitoring Logs and Scores")
        }
    ]

# jbj