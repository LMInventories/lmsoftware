"""The templates list must not issue a query per template/section (N+1)."""
import pytest
from flask_jwt_extended import create_access_token
from sqlalchemy import event

from models import Item, Section, Template, db
from routes.templates import templates_bp


def _seed(n_templates, n_sections=6, n_items=8):
    for t in range(n_templates):
        tpl = Template(name=f'T{t:03d}', inspection_type='check_in')
        db.session.add(tpl)
        db.session.flush()
        for s in range(n_sections):
            sec = Section(template_id=tpl.id, name=f'S{s}', order_index=s)
            db.session.add(sec)
            db.session.flush()
            for i in range(n_items):
                db.session.add(Item(section_id=sec.id, name=f'I{i}', order_index=i))
    db.session.commit()
    db.session.expire_all()


def _count_queries(app, client, headers):
    counter = {'n': 0}

    def _inc(*a, **k):
        counter['n'] += 1
    with app.app_context():
        event.listen(db.engine, 'before_cursor_execute', _inc)
        try:
            r = client.get('/api/templates', headers=headers)
        finally:
            event.remove(db.engine, 'before_cursor_execute', _inc)
    return r, counter['n']


@pytest.mark.parametrize('n', [2, 30])
def test_templates_list_query_count_is_flat(app, world, n):
    app.register_blueprint(templates_bp, url_prefix='/api/templates')
    _seed(n)
    token = create_access_token(identity=str(world['manager'].id))
    r, queries = _count_queries(app, app.test_client(), {'Authorization': f'Bearer {token}'})
    assert r.status_code == 200
    assert len(r.json) == n and len(r.json[0]['sections']) == 6 and len(r.json[0]['sections'][0]['items']) == 8
    # user lookup + templates + sections + items (+ a little headroom) — independent of n
    assert queries <= 6, f'{queries} queries for {n} templates'
