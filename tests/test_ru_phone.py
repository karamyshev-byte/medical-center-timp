from test_v3 import client, post, app, User, cipher
from ru_phone import normalize_ru_phone
import pytest


@pytest.mark.parametrize('number', ['+79001234567', '89001234567', '79001234567', '+74951234567'])
def test_ru_formats(number):
    assert normalize_ru_phone(number) == '7' + number[-10:]


@pytest.mark.parametrize('number', ['+77011234567','87011234567','+375291234567','+12025550123',
                                    '70000000000','7900123456','790012345678','текст','+7 9001234567',''])
def test_invalid_phone(number):
    assert normalize_ru_phone(number) is None


def test_registration_phone(client):
    data = dict(login='newclient', password='testing-1234567')
    response = post(client, '/register', dict(data, phone='+77011234567'))
    assert response.status_code == 400
    assert 'Неверный формат номера' in response.text and '+79001234567' in response.text
    with app.app_context():
        assert User.query.filter_by(login='newclient').first() is None
    assert post(client, '/register', dict(data, phone='89001234567')).status_code == 302
    with app.app_context():
        user = User.query.filter_by(login='newclient').one()
        assert cipher.decrypt(user.phone) == b'79001234567'
