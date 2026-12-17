"""Company branding for the emails and invoices InspectPro sends on the company's own behalf.

Everything comes from Settings > General (SystemSetting: logo, company_name, address, email, phone,
website). The Billing "company name" setting, when filled in, overrides just the name. Nothing here
ever raises: no logo, or a logo that cannot be loaded, simply means a text company name is used.
"""
from __future__ import annotations

import io
from typing import Optional

from services import billing

from services import profile as _profile
DEFAULT_NAME = 'InspectPro' if _profile.is_customer() else 'L&M Inventories'
LOGO_MAX_WIDTH = 480          # px; plenty for a 200px-wide display on a retina screen, and light for email
LOGO_MAX_HEIGHT = 240

_cache: dict = {}             # raw logo setting -> (png bytes, width, height) | None


def _general() -> dict:
    from models import SystemSetting
    keys = ('logo', 'company_name', 'address_line1', 'address_line2', 'city', 'postcode', 'email', 'phone', 'website')
    rows = SystemSetting.query.filter(SystemSetting.key.in_(keys)).all()
    return {r.key: (r.value or '').strip() for r in rows}


def company_name(general: Optional[dict] = None) -> str:
    override = (billing.get_settings().get('company_name') or '').strip()
    return override or (general if general is not None else _general()).get('company_name') or DEFAULT_NAME


def _prepare_logo(raw: str):
    """(png bytes, width, height) of the logo, flattened onto white and shrunk; None if unusable."""
    if raw in _cache:
        return _cache[raw]
    result = None
    try:
        from PIL import Image
        from routes.pdf_generator import _load_image_bytes
        img = Image.open(io.BytesIO(_load_image_bytes(raw)))
        img.load()
        if img.mode in ('RGBA', 'LA', 'P'):
            img = img.convert('RGBA')
            flat = Image.new('RGB', img.size, (255, 255, 255))
            flat.paste(img, mask=img.split()[-1])
            img = flat
        else:
            img = img.convert('RGB')
        img.thumbnail((LOGO_MAX_WIDTH, LOGO_MAX_HEIGHT))
        out = io.BytesIO()
        img.save(out, 'PNG', optimize=True)
        result = (out.getvalue(), img.width, img.height)
    except Exception:
        result = None
    if len(_cache) > 8:
        _cache.clear()
    _cache[raw] = result
    return result


def get_branding() -> dict:
    """{name, logo (png bytes|None), logo_size ((w, h)|None), address_lines, email, phone, website}"""
    general = _general()
    logo = _prepare_logo(general['logo']) if general.get('logo') else None
    town = ' '.join(p for p in (general.get('city'), general.get('postcode')) if p)
    return {
        'name': company_name(general),
        'logo': logo[0] if logo else None,
        'logo_size': (logo[1], logo[2]) if logo else None,
        'address_lines': [x for x in (general.get('address_line1'), general.get('address_line2'), town) if x],
        'email': general.get('email', ''),
        'phone': general.get('phone', ''),
        'website': general.get('website', ''),
    }
