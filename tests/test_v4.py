from test_v3 import client, post, login, app, db, Visit, Audit
from app import Doctor, Recovery, moscow, finish_due, doctors_seed, User
from datetime import timedelta
import re
import pytest


def booking():
    with app.app_context():
        doctors_seed()
        db.session.commit()
    return dict(service='Консультация', doctor=1, date=str(moscow().date()+timedelta(days=1)), time='10:00')


def test_booking(client):
    login(client,'alice')
    data = booking()
    assert post(client,'/visit',data).status_code == 302
    assert 'отправлена' in client.get('/visit/2').text
    assert post(client,'/visit',dict(data, doctor=2)).status_code == 409
    login(client,'bob')
    assert post(client,'/visit',data).status_code == 409
    assert post(client,'/visit/2/edit',dict(data,action='confirm')).status_code == 403
    login(client,'employee')
    for action in ('save','confirm'):
        assert post(client,'/visit/2/edit',dict(data,action=action,doctor=2)).status_code == 302
    login(client,'alice')
    html = client.get('/visit/2').text
    assert 'Волков' in html and 'employee' in html
    assert post(client,'/pay/2').status_code == 302
    with app.app_context():
        v=db.session.get(Visit,2)
        v.starts_at=moscow()-timedelta(minutes=31)
        db.session.commit()
        finish_due()
        finish_due()
        assert v.status=='completed'
        assert Audit.query.filter(Audit.event.like('auto_completed%')).count()==1


def test_expiry_cancel(client):
    login(client,'alice')
    data=booking()
    assert post(client,'/visit',dict(data,date='2020-01-01')).status_code==400
    assert post(client,'/visit',data).status_code==302
    login(client,'employee')
    assert post(client,'/visit/2/edit',dict(action='cancel')).status_code==302
    login(client,'alice')
    assert post(client,'/visit',data).status_code==302
    with app.app_context():
        db.session.get(Visit,3).starts_at=moscow()-timedelta(minutes=1)
        db.session.commit()
        finish_due()
        assert db.session.get(Visit,3).status=='expired'


def test_recovery(client):
    login(client,'alice')
    assert client.get('/admin/reset/1').status_code==403
    admin=app.test_client()
    login(admin,'admin')
    assert admin.get('/admin/reset/3').status_code==403
    assert post(admin,'/admin/reset/1',{}).status_code==403
    form=dict(verified='yes',password='password-123456')
    def issue():
        return re.search('<code>(.+)</code>',post(admin,'/admin/reset/1',form).text)[1]
    code=issue()
    assert client.get('/visit/1').status_code==403
    data=dict(code=code,password='new-password-123',repeat='new-password-123')
    with app.app_context():
        token=db.session.get(Recovery,1)
        assert token.digest!=code
        token.expires=0
        db.session.commit()
    assert post(client,'/reset',data).status_code==400
    data['code']=issue()
    assert post(client,'/reset',data).status_code==302
    assert post(client,'/reset',data).status_code==400
    assert post(client,'/login',dict(login='alice',password='password-123456')).status_code==401
    assert post(client,'/login',dict(login='alice',password=data['password'])).status_code==302


def test_messages(client):
    assert 'только цифры' in post(client,'/register',dict(phone='текст')).text
    assert post(client,'/register',dict(role='admin')).status_code==403
    login(client,'alice')
    assert 'свой ID' in post(client,'/link',dict(member=1)).text
    assert 'не найден' in post(client,'/link',dict(member=999)).text
    assert 'повышение прав' in post(client,'/admin/users/1/role',dict(role='admin')).text
    assert 'подлинность формы' in client.post('/admin/users/1/role').text
