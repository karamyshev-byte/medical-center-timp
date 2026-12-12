import os, re
import pytest
from cryptography.fernet import Fernet
os.environ.update(SECRET_KEY='test-only-secret',FERNET_KEY=Fernet.generate_key().decode(),DATABASE_URL='sqlite://',LOCAL_HTTP='1')
from app import app, db, User, Visit, Link, cipher, bcrypt

@pytest.fixture
def client():
    app.config.update(TESTING=True)
    with app.app_context():
        db.create_all()
        for name,role in [('alice','client'),('bob','client'),('staff','staff')]:
            db.session.add(User(login=name,role=role,password=bcrypt.generate_password_hash('test-password-123').decode(),phone=cipher.encrypt(b'test-phone')))
        db.session.flush()
        db.session.add(Visit(patient=2,service='Test',amount=100))
        db.session.commit()
    yield app.test_client()
    with app.app_context(): db.drop_all()

def post(c,url,data=None):
    page=c.get('/login').get_data(as_text=True)
    token=re.search(r'name="csrf_token" value="([^"]+)"',page).group(1)
    return c.post(url,data={**(data or {}),'csrf_token':token})

def login(c,name):
    assert post(c,'/login',{'login':name,'password':'test-password-123'}).status_code==302

def test_family_access(client):
    login(client,'alice')
    assert client.get('/visit/1').status_code==403
    assert post(client,'/link',{'member':2}).status_code==302
    assert client.get('/visit/1').status_code==403
    assert post(client,'/accept/2').status_code==404
    login(client,'bob')
    assert post(client,'/accept/1').status_code==302
    login(client,'alice')
    assert client.get('/visit/1').status_code==200
    assert post(client,'/pay/1').status_code==403
    assert post(client,'/revoke/1/2').status_code==302
    assert client.get('/visit/1').status_code==403

def test_csrf_and_roles(client):
    login(client,'alice')
    assert client.post('/visit',data={'service':'Консультация'}).status_code==400
    assert post(client,'/complete/1').status_code==403
    assert client.get('/audit').status_code==403

def test_owner_payment(client):
    login(client,'bob')
    assert post(client,'/pay/1').status_code==302
    with app.app_context(): assert db.session.get(Visit,1).paid
