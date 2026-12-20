"""Изолированные проверки ролей, разрешений и защиты от горизонтального доступа."""
import os
import re

import pytest
from cryptography.fernet import Fernet

os.environ['SECRET_KEY'] = 'test-secret-key'
os.environ['DATABASE_URL'] = 'sqlite://'
os.environ['FERNET_KEY'] = Fernet.generate_key().decode()
os.environ['LOCAL_HTTP'] = '1'

from app import app, bcrypt, cipher, db, Audit, Link, User, Visit  # noqa: E402


@pytest.fixture
def client():
    app.config.update(TESTING=True, SQLALCHEMY_DATABASE_URI='sqlite://')
    with app.app_context():
        db.create_all()
        for login, role in [('alice', 'client'), ('bob', 'client'), ('admin', 'admin'), ('employee', 'staff')]:
            db.session.add(User(login=login, role=role,
                password=bcrypt.generate_password_hash('password-123456').decode(),
                phone=cipher.encrypt(b'test')))
        db.session.flush()
        db.session.add(Visit(patient=2, service='Консультация', amount=1500))
        db.session.commit()
    yield app.test_client()
    with app.app_context():
        db.session.remove()
        db.drop_all()


def post(client, route, data=None):
    # Flask-WTF принимает токен с любой GET-формы текущей пользовательской сессии.
    html = client.get('/login').get_data(as_text=True)
    token = re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)
    return client.post(route, data={**(data or {}), 'csrf_token': token})


def login(client, username):
    assert post(client, '/login', {'login': username, 'password': 'password-123456'}).status_code == 302


def test_family_permission_payment_and_revoke(client):
    login(client, 'alice')
    assert client.get('/visit/1').status_code == 403
    assert post(client, '/pay/1').status_code == 403
    assert post(client, '/link', {'member': 2}).status_code == 302
    login(client, 'bob')
    assert post(client, '/accept/1').status_code == 302
    login(client, 'alice')
    assert client.get('/visit/1').status_code == 200
    assert post(client, '/pay/1').status_code == 403
    login(client, 'bob')
    assert post(client, '/family/permission/1', {'allow_payment': 'yes'}).status_code == 302
    login(client, 'alice')
    assert post(client, '/pay/1').status_code == 302
    with app.app_context():
        assert db.session.get(Visit, 1).paid is True
        assert Audit.query.filter(Audit.event.like('demo_payment%')).count() == 1
    assert post(client, '/revoke/1/2').status_code == 302
    assert client.get('/visit/1').status_code == 403
    assert post(client, '/pay/1').status_code == 403


def test_bob_controls_only_own_permission(client):
    login(client, 'alice')
    assert post(client, '/family/permission/1', {'allow_payment': 'yes'}).status_code == 404
    assert post(client, '/link', {'member': 2}).status_code == 302
    login(client, 'bob')
    assert post(client, '/accept/1').status_code == 302
    login(client, 'alice')
    assert post(client, '/family/permission/1', {'allow_payment': 'yes'}).status_code == 404
    with app.app_context():
        assert not db.session.get(Link, (1, 2)).can_pay


def test_admin_roles_and_audit(client):
    login(client, 'alice')
    assert client.get('/admin').status_code == 403
    assert post(client, '/admin/users/2/role', {'role': 'staff'}).status_code == 403
    login(client, 'admin')
    assert client.get('/admin').status_code == 200
    assert post(client, '/admin/users/3/role', {'role': 'client'}).status_code == 403
    assert post(client, '/admin/users/2/role', {'role': 'admin'}).status_code == 403
    assert post(client, '/admin/users/2/role', {'role': 'staff'}).status_code == 302
    with app.app_context():
        assert db.session.get(User, 2).role == 'staff'
        assert Audit.query.filter(Audit.event.like('role_change id=2%')).count() == 1


def test_csrf_and_employee_permissions(client):
    login(client, 'alice')
    assert client.post('/visit', data={'service': 'Консультация'}).status_code == 400
    assert post(client, '/complete/1').status_code == 403
    login(client, 'employee')
    assert post(client, '/complete/1').status_code == 302
