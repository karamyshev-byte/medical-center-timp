"""Проверка атрибутов Set-Cookie в HTTPS-режиме на SQLite."""
import os
import re
from cryptography.fernet import Fernet

os.environ.update(SECRET_KEY='test-https-only', DATABASE_URL='sqlite://',
                  FERNET_KEY=Fernet.generate_key().decode(), LOCAL_HTTP='1')
from app import app, db, User, bcrypt, cipher


def test_secure_cookie_on_https_login(monkeypatch):
    monkeypatch.setitem(app.config, 'TESTING', True)
    monkeypatch.setitem(app.config, 'SESSION_COOKIE_SECURE', True)
    origin = 'https://localhost'
    with app.app_context():
        db.create_all()
        try:
            db.session.add(User(login='tls-user', role='client',
                                password=bcrypt.generate_password_hash('test-password-123').decode(),
                                phone=cipher.encrypt(b'test')))
            db.session.commit()
            with app.test_client() as client:
                html = client.get('/login', base_url=origin).get_data(as_text=True)
                token = re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)
                response = client.post('/login', base_url=origin,
                                       headers={'Referer': origin + '/login'},
                                       data={'login': 'tls-user', 'password': 'test-password-123',
                                             'csrf_token': token})
                assert response.status_code == 302
                cookie = next(c for c in response.headers.getlist('Set-Cookie')
                              if c.startswith(app.config['SESSION_COOKIE_NAME'] + '='))
                attrs = {part.strip() for part in cookie.split(';')[1:]}
                assert {'Secure', 'HttpOnly', 'SameSite=Lax'} <= attrs
                # Действительная авторизация, а не только выдача cookie для CSRF.
                assert client.get('/', base_url=origin).status_code == 200
                assert 'tls-user' in client.get('/', base_url=origin).get_data(as_text=True)
        finally:
            db.session.remove()
            db.drop_all()
