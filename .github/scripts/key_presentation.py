"""Shared, public-facing GPG fingerprint card."""
from html import escape


def fingerprint_card(fingerprint, element_id):
    value = escape(fingerprint)
    target = escape(element_id, quote=True)
    status = target + "-status"
    return (f'<div class="gpg-key"><dl class="keys">'
            '<dt>GPG Key Fingerprint</dt><dd><div class="fingerprint-row">'
            f'<code id="{target}" tabindex="0">{value}</code>'
            f'<button type="button" class="fingerprint-copy" '
            f'data-copy-fingerprint="{target}" data-copy-status="{status}" '
            f'aria-label="Copy GPG key fingerprint" aria-describedby="{target}">Copy</button>'
            '</div>'
            f'<span id="{status}" class="copy-status" role="status" '
            'aria-live="polite" aria-atomic="true"></span></dd></dl></div>')
