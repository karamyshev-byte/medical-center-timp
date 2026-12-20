"""Тесты КП: XSS, SQL-инъекции и жизненный цикл сессии.

Запуск из корня проекта:
    .\\.venv\\Scripts\\python.exe -m pytest -q tests/test_input_security.py

Тесты используют ВРЕМЕННУЮ SQLite-БД; реальная PostgreSQL medical не меняется.
"""

import os
import re

import pytest
from cryptography.fernet import Fernet

# Изоляция от локальной PostgreSQL: значения задаются ДО импорта приложения.
os.environ.update(
    SECRET_KEY="course-project-security-test-only",
    DATABASE_URL="sqlite://",
    FERNET_KEY=Fernet.generate_key().decode(),
    LOCAL_HTTP="1",
)

from app import app, bcrypt, cipher, db, User, Visit  # noqa: E402


@pytest.fixture
def client():
    app.config.update(TESTING=True)
    with app.app_context():
        db.create_all()
        db.session.add(
            User(
                login="alice",
                role="client",
                password=bcrypt.generate_password_hash("test-password-123").decode(),
                phone=cipher.encrypt(b"test-phone"),
            )
        )
        db.session.flush()
        db.session.add(Visit(patient=1, service="Консультация", amount=1500))
        db.session.commit()
    with app.test_client() as testing_client:
        yield testing_client
    with app.app_context():
        db.session.remove()
        db.drop_all()


def csrf_token(client):
    content = client.get("/login").get_data(as_text=True)
    match = re.search(r'name="csrf_token" value="([^"]+)"', content)
    assert match, "Не найден CSRF-токен формы"
    return match.group(1)


def post(client, route, data=None):
    return client.post(route, data={**(data or {}), "csrf_token": csrf_token(client)})


def login(client, username, password="test-password-123"):
    response = post(client, "/login", {"login": username, "password": password})
    assert response.status_code == 302
    return response


def test_sql_injection_does_not_bypass_login(client):
    # Проверяем конкретную строку в собственном учебном приложении.
    attack = "alice' OR '1'='1"
    result = post(client, "/login", {"login": attack, "password": "wrong-password"})
    assert result.status_code == 401
    with client.session_transaction() as sess:
        assert "sid" not in sess
    assert client.get("/audit").status_code == 403


def test_unexpected_service_input_is_rejected(client):
    login(client, "alice")
    attack = "Консультация'; DROP TABLE visit; --"
    result = post(client, "/visit", {"service": attack})
    assert result.status_code == 400
    with app.app_context():
        assert db.session.query(Visit).count() == 1


def test_xss_payload_is_escaped_in_patient_dashboard(client):
    # Пользовательский логин выводится только как текст, а не HTML-разметка.
    payload = "<svg onload=alert(1)>"
    result = post(client, "/register", {
        "login": payload,
        "password": "test-password-123",
        "phone": "79001234567",
    })
    assert result.status_code == 302
    login(client, payload)
    html = client.get("/").get_data(as_text=True)
    assert "&lt;svg onload=alert(1)&gt;" in html
    assert payload not in html


def test_logout_invalidates_private_session(client):
    response = login(client, "alice")
    cookie = response.headers.get("Set-Cookie", "")
    assert "HttpOnly" in cookie
    assert "SameSite=Lax" in cookie
    assert client.get("/visit/1").status_code == 200
    assert post(client, "/logout").status_code == 302
    assert client.get("/visit/1").status_code == 403
