"""The properties list must not run a query per property (deferred photo column)."""
import pytest
from flask_jwt_extended import create_access_token
from sqlalchemy import event

from models import Client, Property, db
from routes.properties import properties_bp, invalidate_properties_cache


def _seed(n):
    c = Client(name='Agency', email='a@example.com')
    db.session.add(c)
    db.session.flush()
    for i in range(n):
        photo = 'https://cdn.example.com/p.jpg' if i == 0 else ('data:image/jpeg;base64,' + 'A' * 5000 if i == 1 else None)
        db.session.add(Property(client_id=c.id, address=f'{i} High St', overview_photo=photo))
    db.session.commit()
    db.session.expire_all()


@pytest.mark.parametrize('n', [3, 40])
def test_list_query_count_is_flat_and_photos_filtered(app, world, n):
    app.register_blueprint(properties_bp, url_prefix='/api/properties')
    invalidate_properties_cache()
    _seed(n)
    token = create_access_token(identity=str(world['manager'].id))
    counter = {'n': 0}
    inc = lambda *a, **k: counter.__setitem__('n', counter['n'] + 1)
    event.listen(db.engine, 'before_cursor_execute', inc)
    try:
        r = app.test_client().get('/api/properties', headers={'Authorization': f'Bearer {token}'})
    finally:
        event.remove(db.engine, 'before_cursor_execute', inc)
    assert r.status_code == 200
    rows = {p['address']: p for p in r.json if p['address'].endswith('High St') and p['address'][0].isdigit()}
    assert rows['0 High St']['overview_photo'] == 'https://cdn.example.com/p.jpg'   # URL kept
    assert rows['1 High St']['overview_photo'] is None                              # base64 stripped
    assert rows['2 High St']['overview_photo'] is None
    assert counter['n'] <= 4, f'{counter["n"]} queries for {n} properties'
