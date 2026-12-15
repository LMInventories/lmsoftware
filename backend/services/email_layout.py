"""The branded email layout for invoice and pre-inspection emails (not report emails: those keep
InspectPro's own branding in routes/email_service.py).

Table-based with inline styles so Outlook renders it. The company logo travels as an inline (CID)
attachment, because Gmail and Outlook block data: images and there is no public logo URL.
"""
from __future__ import annotations

import html as _html

from services import branding

LOGO_CID = 'company-logo'
ACCENT = '#1e3a8a'


def _esc(value) -> str:
    return _html.escape(str(value or ''))


def _footer(b: dict) -> str:
    lines = [f'<b style="color:#475569;">{_esc(b["name"])}</b>']
    if b['address_lines']:
        lines.append(_esc(', '.join(b['address_lines'])))
    contact = []
    if b['phone']:
        contact.append(_esc(b['phone']))
    if b['email']:
        contact.append(f'<a href="mailto:{_esc(b["email"])}" style="color:#64748b;text-decoration:none;">{_esc(b["email"])}</a>')
    if b['website']:
        url = b['website'] if b['website'].startswith('http') else 'https://' + b['website']
        contact.append(f'<a href="{_esc(url)}" style="color:#64748b;text-decoration:none;">{_esc(b["website"])}</a>')
    if contact:
        lines.append(' &middot; '.join(contact))
    return '<br/>'.join(lines)


def wrap(body_html: str, title: str = '') -> tuple[str, list]:
    """(full html, inline_images) for the company-branded layout around an already-built body."""
    b = branding.get_branding()
    if b['logo']:
        w, h = b['logo_size']
        show_w = min(200, w)
        show_h = max(1, round(h * show_w / w))
        header = (f'<img src="cid:{LOGO_CID}" alt="{_esc(b["name"])}" width="{show_w}" height="{show_h}" '
                  f'style="display:inline-block;width:{show_w}px;height:auto;border:0;" />')
        inline = [(LOGO_CID, b['logo'], 'logo.png')]
    else:
        header = (f'<span style="font-family:Arial,Helvetica,sans-serif;font-size:22px;font-weight:bold;'
                  f'color:{ACCENT};">{_esc(b["name"])}</span>')
        inline = []

    page = f"""<!DOCTYPE html>
<html lang="en" xmlns="http://www.w3.org/1999/xhtml" xmlns:v="urn:schemas-microsoft-com:vml" xmlns:o="urn:schemas-microsoft-com:office:office">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<meta http-equiv="X-UA-Compatible" content="IE=edge"/>
<meta name="x-apple-disable-message-reformatting"/>
<title>{_esc(title or b["name"])}</title>
<!--[if mso]>
<noscript><xml><o:OfficeDocumentSettings><o:PixelsPerInch>96</o:PixelsPerInch></o:OfficeDocumentSettings></xml></noscript>
<![endif]-->
<style>
  body, table, td {{ font-family: Arial, Helvetica, sans-serif !important; }}
  img {{ border: 0; line-height: 100%; outline: none; text-decoration: none; }}
  table {{ border-collapse: collapse !important; }}
  body {{ margin: 0 !important; padding: 0 !important; background-color: #f1f5f9; }}
  @media only screen and (max-width: 620px) {{
    .email-container {{ width: 100% !important; }}
    td.body-pad {{ padding: 22px !important; }}
  }}
</style>
</head>
<body style="margin:0;padding:0;background-color:#f1f5f9;">
<table role="presentation" cellspacing="0" cellpadding="0" border="0" width="100%" style="background-color:#f1f5f9;">
  <tr>
    <td align="center" style="padding:28px 16px;">
      <table role="presentation" cellspacing="0" cellpadding="0" border="0" width="620" class="email-container" style="width:620px;max-width:620px;background-color:#ffffff;border:1px solid #e2e8f0;">
        <tr>
          <td align="center" style="padding:28px 32px 22px 32px;background-color:#ffffff;border-bottom:3px solid {ACCENT};">
            {header}
          </td>
        </tr>
        <tr>
          <td class="body-pad" style="padding:30px 36px;font-family:Arial,Helvetica,sans-serif;font-size:15px;color:#334155;line-height:1.65;">
            {body_html}
          </td>
        </tr>
        <tr>
          <td align="center" style="padding:20px 32px;background-color:#f8fafc;border-top:1px solid #e2e8f0;font-family:Arial,Helvetica,sans-serif;font-size:12px;color:#64748b;line-height:1.7;">
            {_footer(b)}
          </td>
        </tr>
      </table>
    </td>
  </tr>
</table>
</body>
</html>"""
    return page, inline
