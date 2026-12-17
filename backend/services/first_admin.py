"""First admin for a new company's server.

The Platform creates the server with BOOTSTRAP_ADMIN_EMAIL / BOOTSTRAP_ADMIN_NAME set. On boot, the starter Admin
account takes that name and email, gets an unusable password, and the person is emailed a one-time link (valid for
7 days) to choose their own. No password is ever shown to anyone. Runs once; only on a company's own server."""
import os
import secrets
from datetime import datetime, timedelta

from models import SystemSetting, User, db
from services import profile

MARK = 'first_admin_invited'
STARTER_EMAIL = 'admin@example.com'
INVITE_DAYS = 7


def invite_first_admin():
    """Returns 'invited', 'skipped' or 'email-failed' (so it is retried on the next start)."""
    email = (os.environ.get('BOOTSTRAP_ADMIN_EMAIL') or '').strip().lower()
    if not (profile.is_customer() and email) or SystemSetting.query.filter_by(key=MARK).first():
        return 'skipped'
    user = User.query.filter(db.func.lower(User.email) == email).first() or User.query.filter_by(email=STARTER_EMAIL).first()
    if user is None:
        return 'skipped'
    name = (os.environ.get('BOOTSTRAP_ADMIN_NAME') or '').strip()
    user.email = email
    if name:
        user.name = name
    user.role = 'admin'
    if not user.reset_token or not user.reset_token_expiry or user.reset_token_expiry < datetime.utcnow():
        user.set_password(secrets.token_urlsafe(24))          # unusable until they choose their own
    user.reset_token = secrets.token_urlsafe(32)
    user.reset_token_expiry = datetime.utcnow() + timedelta(days=INVITE_DAYS)
    db.session.commit()

    base = (os.environ.get('APP_BASE_URL') or '').rstrip('/')
    from routes.email_service import send_welcome_invite
    ok, _err = send_welcome_invite(user, f'{base}/reset-password?token={user.reset_token}')
    if not ok:
        return 'email-failed'
    db.session.add(SystemSetting(key=MARK, value='1'))
    db.session.commit()
    return 'invited'
