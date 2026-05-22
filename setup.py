# -*- coding: utf-8 -*-
import frappe

def validate_api_key_configured():
    """
    Validates if the Anthropic API Key has been set in the site configurations.
    Returns: bool
    """
    api_key = frappe.conf.get("anthropic_api_key")
    if not api_key:
        print("\n" + "="*80)
        print(" WARNING: Anthropic API key 'anthropic_api_key' is not configured!")
        print(" Please run the following command to set it:")
        print(" bench --site <site_name> set-config anthropic_api_key <your_api_key>")
        print("="*80 + "\n")
        return False
    else:
        print("\n" + "="*80)
        print(" SUCCESS: Anthropic API key is configured successfully.")
        print("="*80 + "\n")
        return True
