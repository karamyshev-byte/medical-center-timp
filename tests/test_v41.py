from test_v3 import client, post, login, app, db, Visit
from test_v4 import booking
from app import finish_due
from history import fill


def test_available_times(client):
    login(client, 'alice')
    data = booking()
    def free(doctor):
        result = client.get('/availability/'+str(doctor))
        day = next(x for x in result.json['days'] if x['date']==data['date'])
        return day['times'][data['time']]
    assert free(1)
    assert post(client,'/visit',data).status_code==302
    assert not free(1) and not free(2)
    login(client, 'bob')
    assert not free(1) and free(2)
    assert post(client,'/visit',data).status_code==409
    login(client,'employee')
    result=client.get('/availability/1?visit=2')
    assert next(x for x in result.json['days'] if x['date']==data['date'])['times']['10:00']
    assert post(client,'/visit/2/edit',dict(action='cancel')).status_code==302
    login(client,'bob')
    assert free(1)


def test_specific_feedback(client):
    for pw in ['123','я'*11]:
        r=post(client,'/reset',dict(code='test',password=pw,repeat=pw))
        assert r.status_code==400 and 'Пароль не подходит' in r.text and 'Действие не выполнено' not in r.text
    login(client,'alice')
    for member in [0,999,99999999999]:
        r=post(client,'/link',dict(member=member))
        assert r.status_code==400 and 'Такого ID не существует' in r.text and 'Семейные аккаунты' in r.text


def test_demo_history(client):
    data=booking()
    with app.app_context():
        v=db.session.get(Visit,1)
        assert fill()==1 and v.starts_at is None
        assert fill(True)==1
        db.session.commit()
        finish_due()
        assert v.demo_schedule and v.status=='new' and v.doctor_id and v.starts_at and not v.paid
        assert fill(True)==0
    login(client,'employee')
    assert post(client,'/visit/1/edit',dict(data,action='confirm')).status_code==302
    with app.app_context():
        assert not db.session.get(Visit,1).demo_schedule
