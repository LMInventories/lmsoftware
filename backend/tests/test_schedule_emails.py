"""The daily schedule email goes to anyone with a job tomorrow, whatever their role."""
from datetime import date, datetime, timedelta

from models import Inspection, db


def test_manager_with_a_job_gets_a_schedule_email(app, world, monkeypatch):
    import routes.email_notifications as en
    tomorrow = date.today() + timedelta(days=1)
    db.session.add(Inspection(property_id=world['property'].id, inspection_type='check_in', pdf_import=False,
                              inspector_id=world['manager'].id,
                              conduct_date=datetime.combine(tomorrow, datetime.min.time())))
    db.session.commit()

    sent_to = []
    monkeypatch.setattr('routes.email_service.send_clerk_daily_summary',
                        lambda user, tuples, **kw: (sent_to.append(user.name) or (True, None)))
    sent, errors = en._send_all_clerk_summaries()
    assert sent_to == ['Mia Manager'] and sent == 1 and not errors   # the clerk has no job, so no email


# ── Admin tasks section ─────────────────────────────────────────────────────

def _job(world, who, days, itype='check_in', **kw):
    day = datetime.combine(date.today() + timedelta(days=days), datetime.min.time())
    insp = Inspection(property_id=world['property'].id, inspection_type=itype, pdf_import=False,
                      inspector_id=world[who].id, conduct_date=day, status=kw.pop('status', 'assigned'), **kw)
    db.session.add(insp)
    db.session.commit()
    return insp


def _capture(monkeypatch):
    import routes.email_notifications as en
    got = {}
    monkeypatch.setattr('routes.email_service.send_clerk_daily_summary',
                        lambda user, tuples, **kw: (got.__setitem__(user.name, kw.get('admin_tasks')) or (True, None)))
    en._send_all_clerk_summaries()
    return got


def test_manager_sheet_lists_unconfirmed_check_ins_and_outs_within_seven_days(app, world, monkeypatch):
    _job(world, 'manager', 1)                                  # on the sheet itself
    inside = _job(world, 'manager', 8, 'check_out')            # sheet day + 7: included
    _job(world, 'manager', 9)                                  # sheet day + 8: too far
    _job(world, 'manager', 4, tenant_confirmed=True)           # already arranged
    _job(world, 'manager', 4, 'midterm')                       # not a CI/CO
    _job(world, 'manager', 4, status='active')                 # already started
    got = _capture(monkeypatch)
    ids = [i.id for i, _ in got['Mia Manager']]
    assert len(ids) == 2 and inside.id in ids


def test_clerk_sheet_has_no_admin_tasks(app, world, monkeypatch):
    _job(world, 'clerk', 1)
    _job(world, 'clerk', 3)
    got = _capture(monkeypatch)
    assert got['Sam Clerk'] == []


def test_admin_tasks_only_cover_the_managers_own_jobs(app, world, monkeypatch):
    _job(world, 'manager', 1)
    _job(world, 'clerk', 3)
    got = _capture(monkeypatch)
    assert len(got['Mia Manager']) == 1


def test_admin_tasks_render_in_the_email(app, world):
    from routes.email_service import _admin_tasks_html
    insp = _job(world, 'manager', 3, 'check_out')
    html = _admin_tasks_html([(insp, insp.property)], date.today() + timedelta(days=1))
    assert 'Admin tasks' in html and 'Confirm access for Check Out' in html and '+2 days' in html
    assert _admin_tasks_html([], date.today()) == ''


# ── Tasks-only sheets ───────────────────────────────────────────────────────

def test_manager_with_no_jobs_tomorrow_still_gets_a_sheet_while_a_ci_co_is_unarranged(app, world, monkeypatch):
    import routes.email_notifications as en
    job = _job(world, 'manager', 4)            # nothing tomorrow, a check in in 4 days
    calls = []
    monkeypatch.setattr('routes.email_service.send_clerk_daily_summary',
                        lambda user, tuples, **kw: (calls.append((user.name, tuples, kw)) or (True, None)))
    en._send_all_clerk_summaries()
    assert [c[0] for c in calls] == ['Mia Manager']
    _, tuples, kw = calls[0]
    assert tuples == [] and [i.id for i, _ in kw['admin_tasks']] == [job.id]
    assert kw['sheet_date'] == date.today() + timedelta(days=1)

    # Marking it confirmed with the tenant stops the sheets.
    job.tenant_confirmed = True
    db.session.commit()
    calls.clear()
    en._send_all_clerk_summaries()
    assert calls == []


def test_clerks_never_get_a_tasks_only_sheet(app, world, monkeypatch):
    import routes.email_notifications as en
    _job(world, 'clerk', 4)
    calls = []
    monkeypatch.setattr('routes.email_service.send_clerk_daily_summary',
                        lambda user, tuples, **kw: (calls.append(user.name) or (True, None)))
    en._send_all_clerk_summaries()
    assert calls == []


def test_tasks_only_email_renders(app, world, monkeypatch):
    import routes.email_service as es
    job = _job(world, 'manager', 4)
    sent = {}
    monkeypatch.setattr(es, '_send', lambda frm, to, subject, html: (sent.update(subject=subject, html=html) or (True, None)))
    ok, _ = es.send_clerk_daily_summary(world['manager'], [], admin_tasks=[(job, job.property)],
                                        sheet_date=date.today() + timedelta(days=1))
    assert ok and sent['subject'].startswith('Admin tasks for') and 'no inspections tomorrow' in sent['html']
    assert 'Confirm access for Check In' in sent['html']
