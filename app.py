"""Учебная защищенная ИС центра семейной медицины (Flask + PostgreSQL)."""
import hashlib
from ru_phone import normalize_ru_phone, PHONE_ERROR
import time
import re
from flask import flash
from datetime import timedelta
from flask_wtf.csrf import CSRFError
from werkzeug.exceptions import HTTPException
import os
import secrets
from datetime import datetime, timezone
from functools import wraps

from cryptography.fernet import Fernet
from dotenv import load_dotenv
from flask import Flask, abort, redirect, render_template, request, session, url_for
from flask_bcrypt import Bcrypt
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect
from sqlalchemy.exc import IntegrityError

load_dotenv()
app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ['SECRET_KEY'],
    SQLALCHEMY_DATABASE_URI=os.environ['DATABASE_URL'],
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SECURE=os.getenv('LOCAL_HTTP') != '1',
    SESSION_COOKIE_SAMESITE='Lax',
    MAX_CONTENT_LENGTH=16 * 1024,
)
db = SQLAlchemy(app)
csrf = CSRFProtect(app)
bcrypt = Bcrypt(app)
cipher = Fernet(os.environ['FERNET_KEY'].encode())


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    login = db.Column(db.String(80), unique=True, nullable=False)
    password = db.Column(db.String(128), nullable=False)
    role = db.Column(db.String(20), nullable=False, default='client')
    phone = db.Column(db.LargeBinary, nullable=False)


class Link(db.Model):
    owner = db.Column(db.Integer, db.ForeignKey('user.id'), primary_key=True)
    member = db.Column(db.Integer, db.ForeignKey('user.id'), primary_key=True)
    accepted = db.Column(db.Boolean, nullable=False, default=False)
    # Разрешения предоставляет сам владелец персональных данных (member).
    can_pay = db.Column(db.Boolean, nullable=False, default=False)


class Doctor(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)


class Recovery(db.Model):
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), primary_key=True)
    digest = db.Column(db.String(64), unique=True, nullable=False)
    expires = db.Column(db.Float, nullable=False)


PRICES = {'Консультация': 1500, 'Вызов врача': 2500}
DOCTORS = ['Орлова Анна Игоревна', 'Волков Илья Сергеевич', 'Миронова Елена Олеговна']
STATES = dict(new='Ожидает подтверждения', confirmed='Подтверждена',
              completed='Завершена', expired='Срок истёк', cancelled='Отменена')


def moscow():
    return datetime.now(timezone(timedelta(hours=3))).replace(tzinfo=None)


def doctors_seed():
    for name in DOCTORS:
        if not Doctor.query.filter_by(name=name).first():
            db.session.add(Doctor(name=name))


class Visit(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    demo_schedule = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    doctor_id = db.Column(db.Integer, db.ForeignKey('doctor.id'))
    doctor = db.relationship(Doctor)
    confirmed_by = db.Column(db.Integer, db.ForeignKey('user.id'))
    approver = db.relationship(User, foreign_keys=[confirmed_by])
    starts_at = db.Column(db.DateTime)
    patient = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    service = db.Column(db.String(100), nullable=False)
    status = db.Column(db.String(30), default='new')
    amount = db.Column(db.Integer, nullable=False)
    paid = db.Column(db.Boolean, default=False)
    created = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


for field in ('doctor_id', 'patient'):
    active = Visit.status.in_(['new', 'confirmed'])
    db.Index('slot_' + field, getattr(Visit, field), Visit.starts_at,
             unique=True, postgresql_where=active, sqlite_where=active)


class Audit(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    actor = db.Column(db.Integer)
    event = db.Column(db.String(100))
    created = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


class LoginSession(db.Model):
    token = db.Column(db.String(64), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    expires = db.Column(db.Float, nullable=False)


def current():
    hashed = hashlib.sha256(session.get('sid', '').encode()).hexdigest()
    entry = db.session.get(LoginSession, hashed)
    if entry and entry.expires > datetime.now().timestamp():
        return db.session.get(User, entry.user_id)
    return None


def audit(event, actor=None):
    if actor is None:
        user = current()
        actor = user.id if user else None
    db.session.add(Audit(actor=actor, event=event[:100]))
    db.session.commit()


def roles(*allowed):
    def decorate(func):
        @wraps(func)
        def guarded(*args, **kwargs):
            user = current()
            if not user or user.role not in allowed:
                audit('access_denied')
                if not user:
                    abort(403, 'Войдите в систему. Возможно, срок сеанса истёк.')
                if 'admin' in allowed and 'staff' not in allowed:
                    abort(403, 'Доступ разрешён только администратору. Самостоятельное повышение прав запрещено.')
                abort(403, 'Ваша роль не позволяет выполнить это действие. Обратитесь к сотруднику центра.')
            return func(user, *args, **kwargs)
        return guarded
    return decorate


def relationship(user, visit):
    if user.role != 'client' or visit.patient == user.id:
        return None
    return db.session.get(Link, (user.id, visit.patient))


def permitted(user, visit):
    if user.role in ('staff', 'admin') or visit.patient == user.id:
        return True
    relation = relationship(user, visit)
    return bool(relation and relation.accepted)


def can_pay(user, visit):
    if user.role != 'client':
        return False
    if visit.patient == user.id:
        return True
    relation = relationship(user, visit)
    return bool(relation and relation.accepted and relation.can_pay)


def page(template, **context):
    return render_template(template, viewer=current(), **context)


@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        login = request.form.get('login', '').strip()
        password = request.form.get('password', '')
        phone = request.form.get('phone', '').strip()
        if '\x00' in login:
            abort(400, 'Логин содержит недопустимый символ.')
        if request.form.get('role', 'client') != 'client':
            abort(403, 'При регистрации доступна только роль клиента. Самостоятельное повышение прав запрещено.')
        phone = normalize_ru_phone(phone)
        if phone is None:
            return page('register.html', phone_error=PHONE_ERROR), 400
        if not 3 <= len(login) <= 80:
            return page('register.html', error='Введите логин длиной от 3 до 80 символов.'), 400
        if not valid_password(password):
            return page('register.html', error='Введите пароль от 12 символов, максимум 72 байта.'), 400
        if User.query.filter_by(login=login).first():
            return page('register.html', error='Этот логин занят. Выберите другой или войдите.'), 409
        db.session.add(User(login=login, password=bcrypt.generate_password_hash(password).decode(),
                            phone=cipher.encrypt(phone.encode()), role='client'))
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            abort(409, 'Этот логин уже занят. Вернитесь к регистрации и выберите другой.')
        flash('Аккаунт создан. Войдите с указанным паролем.')
        return redirect(url_for('login'))
    return page('register.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('login', '')
        password = request.form.get('password', '')
        if '\x00' in username:
            abort(401)
        user = User.query.filter_by(login=username).with_for_update().first()
        if (not user or not 1 <= len(password.encode()) <= 72
                or not bcrypt.check_password_hash(user.password, password)):
            audit('login_failed')
            abort(401)
        previous = db.session.get(LoginSession, hashlib.sha256(session.get('sid', '').encode()).hexdigest())
        if previous:
            db.session.delete(previous)
        session.clear()
        sid = secrets.token_hex(32)
        session['sid'] = sid
        db.session.add(LoginSession(token=hashlib.sha256(sid.encode()).hexdigest(),
                                    user_id=user.id, expires=datetime.now().timestamp() + 3600))
        db.session.commit()
        audit('login')
        flash('Вы вошли в систему.')
        return redirect(url_for('home'))
    return page('login.html')


@app.post('/logout')
def logout():
    entry = db.session.get(LoginSession, hashlib.sha256(session.get('sid', '').encode()).hexdigest())
    if entry:
        db.session.delete(entry)
        db.session.commit()
    session.clear()
    flash('Вы вышли из системы.')
    return redirect(url_for('home'))


@app.get('/')
def home(family_error=None):
    user = current()
    if not user:
        return page('home.html')
    visits = Visit.query
    if user.role == 'client':
        family_ids = [r.member for r in Link.query.filter_by(owner=user.id, accepted=True)]
        visits = visits.filter(Visit.patient.in_([user.id, *family_ids]))
    state = request.args.get('state')
    if state in STATES:
        visits = visits.filter_by(status=state)
    number = request.args.get('id','').strip()
    if number:
        if not re.fullmatch('[0-9]{1,9}', number):
            abort(400, 'Введите номер заявки цифрами.')
        visits = visits.filter_by(id=int(number))
    return page('dashboard.html', u=user, family_error=family_error, **schedule(),
                visits=visits.order_by(Visit.id.desc()).limit(100).all(),
                incoming=Link.query.filter_by(member=user.id, accepted=False).all(),
                links=Link.query.filter(db.or_(Link.owner == user.id, Link.member == user.id)).all(),
                users={x.id: x.login for x in User.query.all() if x.role == 'client'})


@app.context_processor
def common():
    return dict(states=STATES, prices=PRICES)


def schedule():
    today = moscow().date()
    return dict(doctors=Doctor.query.order_by(Doctor.name).all(),
                first=today, last=today + timedelta(days=60),
                slots=[f'{h:02}:{m}' for h in range(9, 18) for m in ('00', '30')])


def set_booking(v):
    service = request.form.get('service')
    if service not in PRICES:
        abort(400, 'Выберите консультацию или вызов врача.')
    doctor = request.form.get('doctor', type=int)
    if not doctor or not 1 <= doctor <= 2147483647 or not db.session.get(Doctor, doctor):
        abort(400, 'Выберите врача из списка.')
    try:
        start = datetime.strptime(request.form.get('date', '') + ' ' + request.form.get('time', ''), '%Y-%m-%d %H:%M')
    except ValueError:
        abort(400, 'Укажите дату и время приёма.')
    now = moscow()
    if start <= now or start.date() > now.date() + timedelta(days=60):
        abort(400, 'Выберите будущее время в пределах 60 дней по Москве.')
    if not 9 <= start.hour < 18 or start.minute not in (0, 30):
        abort(400, 'Запись доступна с 09:00 до 17:30 с шагом в полчаса.')
    if v.paid and service != v.service:
        abort(409, 'Услуга уже оплачена. Можно изменить врача и время, сохранив услугу.')
    v.demo_schedule = False
    v.service, v.amount = service, PRICES[service]
    v.doctor_id, v.starts_at = doctor, start


def record(v, actor, action):
    db.session.add(Audit(actor=actor, event=f'{action} id={v.id} doctor={v.doctor_id} start={v.starts_at}'))


def finish_due():
    now = moscow()
    rows = (Visit.query.filter(Visit.demo_schedule.is_(False), db.or_(
        db.and_(Visit.status == 'confirmed', Visit.starts_at <= now - timedelta(minutes=30)),
        db.and_(Visit.status == 'new', Visit.starts_at <= now)
    )).order_by(Visit.id).with_for_update(skip_locked=True).all())
    for v in rows:
        v.status = 'completed' if v.status == 'confirmed' else 'expired'
        record(v, None, 'auto_' + v.status)
    db.session.commit()


@app.before_request
def synchronize():
    if any(isinstance(v,int) and v > 2147483647 for v in (request.view_args or {}).values()):
        abort(404)
    if request.endpoint != 'static':
        finish_due()


def start_timer():
    import threading
    def worker():
        while True:
            with app.app_context():
                try:
                    finish_due()
                except Exception:
                    app.logger.exception('Не удалось обновить статусы. Повтор через 30 секунд.')
            time.sleep(30)
    threading.Thread(target=worker, daemon=True).start()


@app.post('/visit')
@roles('client')
def create(user):
    v = Visit(patient=user.id, status='new')
    set_booking(v)
    db.session.add(v)
    db.session.flush()
    record(v, user.id, 'visit_created')
    db.session.commit()
    flash(f'Заявка № {v.id} отправлена. Дождитесь подтверждения сотрудником.')
    return redirect(url_for('detail', id=v.id))


@app.post('/visit/<int:id>/edit')
@roles('staff', 'admin')
def edit(user, id):
    v = Visit.query.filter_by(id=id).with_for_update().first_or_404()
    if v.status not in ('new', 'confirmed'):
        abort(409, 'Заявка закрыта. Для нового приёма создайте другую запись.')
    action = request.form.get('action')
    if action == 'cancel':
        if v.paid:
            abort(409, 'Оплаченную заявку нельзя отменить. Согласуйте перенос с клиентом.')
        v.status = 'cancelled'
        message = 'Заявка отменена. Время снова доступно для записи.'
    elif action in ('save', 'confirm'):
        set_booking(v)
        if action == 'confirm':
            v.confirmed_by, v.status = user.id, 'confirmed'
            message = 'Запись подтверждена. Клиент видит врача, время и ваш логин.'
        else:
            v.confirmed_by, v.status = None, 'new'
            message = 'Изменения сохранены. Подтвердите обновлённую запись.'
    else:
        abort(400, 'Выберите сохранение, подтверждение или отмену.')
    record(v, user.id, 'visit_' + action)
    db.session.commit()
    flash(message)
    return redirect(url_for('detail', id=id))


@app.route('/admin/reset/<int:id>', methods=['GET', 'POST'])
@roles('admin')
def issue(user, id):
    target = User.query.filter_by(id=id).with_for_update().first_or_404()
    if target.role == 'admin':
        abort(403, 'Сброс пароля администратора через сайт запрещён.')
    if request.method == 'GET':
        return page('issue.html', target=target)
    password = request.form.get('password', '')
    if (request.form.get('verified') != 'yes' or not 1 <= len(password.encode()) <= 72
            or not bcrypt.check_password_hash(user.password, password)):
        audit(f'reset_denied target={id}')
        abort(403, 'Подтвердите проверку личности и введите свой пароль администратора.')
    code = secrets.token_urlsafe(24)
    db.session.merge(Recovery(user_id=id, digest=hashlib.sha256(code.encode()).hexdigest(),
                              expires=time.time()+900))
    LoginSession.query.filter_by(user_id=id).delete()
    audit(f'reset_issued target={id}')
    return page('issue.html', target=target, code=code)


@app.route('/reset', methods=['GET', 'POST'])
def reset():
    if request.method == 'GET':
        return page('reset.html')
    password = request.form.get('password', '')
    if len(password) < 12:
        return page('reset.html', error='Пароль не подходит. Введите не менее 12 символов.'), 400
    if len(password.encode()) > 72:
        return page('reset.html', error='Пароль не подходит. Допустимо не более 72 байт в UTF-8.'), 400
    if password != request.form.get('repeat'):
        return page('reset.html', error='Пароли не совпадают. Введите одинаковый пароль в обоих полях.'), 400
    digest = hashlib.sha256(request.form.get('code','').strip().encode()).hexdigest()
    target = User.query.join(Recovery).filter(Recovery.digest == digest).with_for_update(of=User).first()
    if not target or target.role == 'admin' or not Recovery.query.filter_by(
            user_id=target.id, digest=digest).filter(Recovery.expires > time.time()).delete():
        abort(400, 'Код неверен, уже использован или истёк. Запросите новый у администратора.')
    target.password = bcrypt.generate_password_hash(password).decode()
    LoginSession.query.filter_by(user_id=target.id).delete()
    audit('password_changed', target.id)
    session.clear()
    flash('Пароль изменён. Войдите с новым паролем.')
    return redirect('/login')


def valid_password(value):
    return len(value) >= 12 and len(value.encode()) <= 72


@app.errorhandler(IntegrityError)
def conflict(error):
    db.session.rollback()
    message = ('Время уже занято у врача или пациента. Проверьте историю и выберите другое время.'
               if request.endpoint in ('create', 'edit') else 'Запись уже существует. Обновите страницу.')
    return page('error.html', status=409, message=message), 409


@app.errorhandler(HTTPException)
def explain(error):
    db.session.rollback()
    messages = {
        400:'Форма устарела или заполнена неверно. Откройте её заново и повторите действие.',
        401:'Неверный логин или пароль. Проверьте раскладку или восстановите доступ.',
        403:'Недостаточно прав. Проверьте роль и разрешения владельца заявки.',
        404:'Страница, заявка или семейная связь не найдена. Обновите список в кабинете.',
        405:'Этот адрес не поддерживает выбранное действие. Используйте кнопки сайта.',
        409:'Данные изменились. Обновите страницу и повторите действие.',
        413:'Слишком большой объём данных. Сократите введённый текст.',
    }
    message = error.description if re.search('[А-Яа-я]', error.description or '') else messages.get(error.code,'Не удалось обработать запрос. Вернитесь на главную.')
    if isinstance(error, CSRFError):
        message = 'Не удалось проверить подлинность формы. Обновите страницу и отправьте её снова.'
        if request.endpoint == 'admin_role':
            message += ' Менять роли может только администратор. Самостоятельное повышение прав запрещено.'
    return page('error.html', status=error.code, message=message), error.code


@app.errorhandler(500)
def unavailable(error):
    db.session.rollback()
    return render_template('error.html', viewer=None, status=500,
                           message='Сервис временно недоступен. Повторите позже или сообщите администратору.'), 500


@app.get('/visit/<int:id>')
@roles('client', 'staff', 'admin')
def detail(user, id):
    visit = db.get_or_404(Visit, id)
    if not permitted(user, visit):
        audit('object_denied')
        abort(403, 'Владелец не предоставил доступ к этой заявке. Запросите семейную связь.')
    return page('detail.html', v=visit, u=user, allow_pay=can_pay(user, visit), **schedule())


@app.post('/pay/<int:id>')
@roles('client')
def pay(user, id):
    visit = Visit.query.filter_by(id=id).with_for_update().first_or_404()
    if not can_pay(user, visit):
        audit('payment_denied')
        abort(403, 'Оплата недоступна. Владелец должен отдельно разрешить семейную оплату.')
    if visit.status not in ('confirmed', 'completed') and ((visit.starts_at and not visit.demo_schedule) or visit.status != 'new'):
        abort(409, 'Оплатить можно только подтверждённую или завершённую запись.')
    if visit.paid:
        flash('Заявка уже оплачена. Повторного списания нет.')
    else:
        flash('Учебная оплата выполнена. Реальные средства не списываются.')
        visit.paid = True
        db.session.add(Audit(actor=user.id,
                             event=f'demo_payment visit={visit.id} patient={visit.patient}'))
        db.session.commit()
    return redirect(url_for('detail', id=id))


@app.post('/complete/<int:id>')
@roles('staff', 'admin')
def complete(user, id):
    visit = Visit.query.filter_by(id=id).with_for_update().first_or_404()
    if visit.status not in ('new','confirmed') or (visit.starts_at and not visit.demo_schedule and
            (visit.status != 'confirmed' or visit.starts_at > moscow())):
        abort(409, 'Завершить можно только начавшийся подтверждённый приём или старую открытую заявку.')
    flash('Заявка завершена.')
    visit.status = 'completed'
    db.session.add(Audit(actor=user.id, event=f'visit_completed id={id}'))
    db.session.commit()
    return redirect(url_for('detail', id=id))


@app.post('/link')
@roles('client')
def link(user):
    raw = request.form.get('member', '').strip()
    if not re.fullmatch('[0-9]+', raw):
        return home('Введите ID родственника цифрами.'), 400
    member = int(raw) if len(raw) <= 10 else 0
    if not 1 <= member <= 2147483647:
        return home('Такого ID не существует. Проверьте номер клиента.'), 400
    if member == user.id:
        return home('Вы указали свой ID. Введите ID родственника из его личного кабинета.'), 400
    target = User.query.filter_by(id=member).with_for_update().first()
    if not target or target.role != 'client':
        return home('Такого ID не существует. Клиент не найден. Уточните номер у родственника.'), 400
    if db.session.get(Link, (user.id, member)):
        return home('Связь уже есть или ожидает ответа.'), 409
    flash('Запрос отправлен. Дождитесь согласия родственника.')
    db.session.add(Link(owner=user.id, member=member))
    audit(f'family_requested member={member}')
    return redirect(url_for('home'))


@app.post('/accept/<int:owner>')
@roles('client')
def accept(user, owner):
    relation = db.get_or_404(Link, (owner, user.id))
    if relation.accepted:
        abort(409, 'Связь уже подтверждена. Изменить право оплаты можно в кабинете.')
    if not relation.accepted:
        relation.accepted = True
        relation.can_pay = request.form.get('allow_payment') == 'yes'
        db.session.commit()
        audit(f'family_accepted owner={owner} pay={int(relation.can_pay)}')
    flash('Семейный доступ подтверждён.')
    return redirect(url_for('home'))


@app.post('/family/permission/<int:owner>')
@roles('client')
def change_family_permission(user, owner):
    # Только владелец данных вправе изменять разрешение на их оплату.
    relation = db.get_or_404(Link, (owner, user.id))
    if not relation.accepted:
        abort(403, 'Сначала подтвердите семейную связь.')
    permission = request.form.get('allow_payment')
    if permission not in ('yes', 'no'):
        abort(400, 'Выберите разрешение или запрет оплаты.')
    relation.can_pay = permission == 'yes'
    db.session.commit()
    audit(f'family_payment_permission owner={owner} pay={int(relation.can_pay)}')
    flash('Права семейной оплаты сохранены.')
    return redirect(url_for('home'))


@app.post('/revoke/<int:owner>/<int:member>')
@roles('client')
def revoke(user, owner, member):
    if user.id not in (owner, member):
        audit('object_denied')
        abort(403, 'Отозвать связь могут только её участники.')
    relation = db.get_or_404(Link, (owner, member))
    db.session.delete(relation)
    db.session.commit()
    audit(f'family_revoked owner={owner} member={member}')
    flash('Семейная связь удалена. Доступ закрыт.')
    return redirect(url_for('home'))


@app.get('/admin')
@roles('admin')
def admin_panel(user):
    return page('admin.html', u=user,
                total_users=User.query.count(), total_visits=Visit.query.count(),
                unpaid=Visit.query.filter_by(paid=False).count(),
                links_count=Link.query.filter_by(accepted=True).count(),
                accounts=User.query.filter(User.login.contains(request.args.get('q','').strip(), autoescape=True)).order_by(User.id).limit(200).all(),
                recent=Visit.query.order_by(Visit.id.desc()).limit(20).all())


@app.post('/admin/users/<int:user_id>/role')
@roles('admin')
def admin_role(user, user_id):
    target = User.query.filter_by(id=user_id).with_for_update().first_or_404()
    new_role = request.form.get('role', '')
    # Не допускаем повышение до admin, изменение собственной роли и системного админа.
    if target.id == user.id or target.role == 'admin' or new_role not in ('client', 'staff'):
        audit(f'role_change_denied target={user_id}')
        abort(403, 'Нельзя назначить администратора, изменить собственную роль или роль администратора.')
    # Связи могут существовать только у клиентов. Не изменяем роль при их наличии.
    if new_role != 'client' and Link.query.filter(db.or_(Link.owner == target.id, Link.member == target.id)).first():
        abort(409, 'Сначала клиент должен удалить семейные связи и незавершённые запросы.')
    LoginSession.query.filter_by(user_id=target.id).delete()
    Recovery.query.filter_by(user_id=target.id).delete()
    old_role = target.role
    target.role = new_role
    db.session.add(Audit(actor=user.id, event=f'role_change id={user_id} {old_role}->{new_role}'))
    db.session.commit()
    flash('Роль сохранена. Пользователю нужно войти заново.')
    return redirect(url_for('admin_panel'))


@app.get('/audit')
@roles('admin')
def audit_view(user):
    return page('audit.html', events=Audit.query.order_by(Audit.id.desc()).limit(200).all())


@app.after_request
def security_headers(response):
    response.headers['Content-Security-Policy'] = (
        "default-src 'self'; style-src 'self'; frame-ancestors 'none'; "
        "base-uri 'none'; form-action 'self'"
    )
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'same-origin'
    response.headers['Cache-Control'] = 'no-store'
    return response


@app.cli.command('seed')
def seed():
    db.create_all()
    if User.query.count():
        raise RuntimeError('Use an empty database')
    passwords = {role: os.getenv(key, '') for role, key in (
        ('client', 'DEMO_PASSWORD'), ('staff', 'DEMO_STAFF_PASSWORD'),
        ('admin', 'DEMO_ADMIN_PASSWORD'))}
    if (any(not 12 <= len(p.encode()) <= 72 for p in passwords.values())
            or len(set(passwords.values())) != 3):
        raise RuntimeError('Для новой БД задайте три разных DEMO_*PASSWORD в .env (12–72 байта).')
    doctors_seed()
    for i in range(1, 103):
        role = 'admin' if i == 102 else 'staff' if i == 101 else 'client'
        db.session.add(User(login=f'user{i}', password=bcrypt.generate_password_hash(passwords[role]).decode(), role=role,
                            phone=cipher.encrypt(f'test-{i}'.encode())))
    db.session.flush()
    for i in range(5000):
        db.session.add(Visit(patient=i % 100 + 1,
                             service='Вызов врача' if i % 2 else 'Консультация',
                             amount=2500 if i % 2 else 1500,
                             status='completed' if i % 3 == 0 else 'new',
                             paid=i % 4 == 0))
    db.session.commit()


@app.get('/availability/<int:doctor_id>')
@roles('client', 'staff', 'admin')
def availability(user, doctor_id):
    """Только доступность. Клиент не может выбрать чужой идентификатор пациента."""
    db.get_or_404(Doctor, doctor_id)
    active = Visit.query.filter(Visit.status.in_(['new', 'confirmed']),
                                Visit.demo_schedule.is_(False))
    if user.role == 'client':
        patient = user.id
    else:
        editing = request.args.get('visit', type=int)
        if not editing or not 1 <= editing <= 2147483647:
            abort(400, 'Откройте редактируемую запись.')
        visit = db.get_or_404(Visit, editing)
        patient = visit.patient
        active = active.filter(Visit.id != editing)
    now = moscow()
    first = now.replace(hour=0, minute=0, second=0, microsecond=0)
    busy = {start for start, in active.with_entities(Visit.starts_at).filter(
        Visit.starts_at >= first, Visit.starts_at < first + timedelta(days=61),
        db.or_(Visit.doctor_id == doctor_id, Visit.patient == patient))}
    days = []
    for offset in range(61):
        day = first + timedelta(days=offset)
        times = {}
        for step in range(18):
            start = day + timedelta(hours=9, minutes=30*step)
            if start > now:
                times[start.strftime('%H:%M')] = start not in busy
        if times:
            days.append(dict(date=day.date().isoformat(), times=times))
    return dict(days=days)
