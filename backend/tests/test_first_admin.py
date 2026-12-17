"""The first admin of a new company is invited by email, never given a password."""
from datetime import datetime

from models import SystemSetting, User, db
from services import first_admin


def starter():
    u = User(name='Admin', email='admin@example.com', role='admin', password_hash='x')
    db.session.add(u)
    db.session.commit()
    return u


def env(monkeypatch, **kw):
    monkeypatch.setenv('INSTANCE_PROFILE', 'customer')
    monkeypatch.setenv('APP_BASE_URL', 'https://acme.example.test/')
    for k, v in kw.items():
        monkeypatch.setenv(k, v)


def test_does_nothing_on_a_server_that_is_not_a_company_server(app, monkeypatch):
    monkeypatch.setenv('BOOTSTRAP_ADMIN_EMAIL', 'boss@acme.test')
    starter()
    assert first_admin.invite_first_admin() == 'skipped'
    assert User.query.filter_by(email='admin@example.com').first() is not None


def test_the_starter_admin_becomes_the_invited_person(app, monkeypatch):
    env(monkeypatch, BOOTSTRAP_ADMIN_EMAIL='Boss@Acme.test', BOOTSTRAP_ADMIN_NAME='Bea Boss')
    starter()
    sent = {}
    monkeypatch.setattr('routes.email_service.send_welcome_invite', lambda u, url: sent.update(to=u.email, url=url) or (True, None))
    assert first_admin.invite_first_admin() == 'invited'
    u = User.query.filter_by(email='boss@acme.test').first()
    assert u and u.name == 'Bea Boss' and u.role == 'admin'
    assert sent['to'] == 'boss@acme.test'
    assert sent['url'] == f'https://acme.example.test/reset-password?token={u.reset_token}'
    assert u.reset_token_expiry > datetime.utcnow()
    assert not u.check_password('admin123')
    assert first_admin.invite_first_admin() == 'skipped'          # once only


def test_a_failed_email_is_retried_next_start(app, monkeypatch):
    env(monkeypatch, BOOTSTRAP_ADMIN_EMAIL='boss@acme.test')
    starter()
    monkeypatch.setattr('routes.email_service.send_welcome_invite', lambda u, url: (False, 'down'))
    assert first_admin.invite_first_admin() == 'email-failed'
    assert SystemSetting.query.filter_by(key=first_admin.MARK).first() is None
    monkeypatch.setattr('routes.email_service.send_welcome_invite', lambda u, url: (True, None))
    assert first_admin.invite_first_admin() == 'invited'
