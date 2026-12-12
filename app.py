import os, secrets, hashlib
from datetime import datetime, timezone
from functools import wraps
from flask import Flask, request, session, redirect, abort, render_template
from sqlalchemy.exc import IntegrityError
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect
from flask_bcrypt import Bcrypt
from cryptography.fernet import Fernet
from dotenv import load_dotenv
load_dotenv()
app=Flask(__name__)
app.config.update(SECRET_KEY=os.environ['SECRET_KEY'],SQLALCHEMY_DATABASE_URI=os.environ['DATABASE_URL'],SESSION_COOKIE_HTTPONLY=True,SESSION_COOKIE_SECURE=os.getenv('LOCAL_HTTP')!='1',SESSION_COOKIE_SAMESITE='Lax',MAX_CONTENT_LENGTH=16384)
db=SQLAlchemy(app); csrf=CSRFProtect(app); bcrypt=Bcrypt(app); cipher=Fernet(os.environ['FERNET_KEY'].encode())
class User(db.Model):
 id=db.Column(db.Integer,primary_key=True); login=db.Column(db.String(80),unique=True,nullable=False); password=db.Column(db.String(128),nullable=False); role=db.Column(db.String(20),nullable=False,default='client'); phone=db.Column(db.LargeBinary,nullable=False)
class Link(db.Model):
 owner=db.Column(db.Integer,db.ForeignKey('user.id'),primary_key=True); member=db.Column(db.Integer,db.ForeignKey('user.id'),primary_key=True); accepted=db.Column(db.Boolean,default=False,nullable=False)
class Visit(db.Model):
 id=db.Column(db.Integer,primary_key=True); patient=db.Column(db.Integer,db.ForeignKey('user.id'),nullable=False); service=db.Column(db.String(100),nullable=False); status=db.Column(db.String(30),default='new'); amount=db.Column(db.Integer,nullable=False); paid=db.Column(db.Boolean,default=False); created=db.Column(db.DateTime,default=lambda:datetime.now(timezone.utc))
class Audit(db.Model):
 id=db.Column(db.Integer,primary_key=True); actor=db.Column(db.Integer); event=db.Column(db.String(100)); created=db.Column(db.DateTime,default=lambda:datetime.now(timezone.utc))
class LoginSession(db.Model):
 token=db.Column(db.String(64),primary_key=True); user_id=db.Column(db.Integer,db.ForeignKey('user.id')); expires=db.Column(db.Float,nullable=False)
def current():
 s=db.session.get(LoginSession,hashlib.sha256(session.get('sid','').encode()).hexdigest()); return db.session.get(User,s.user_id) if s and s.expires>datetime.now().timestamp() else None
def audit(event):
 u=current(); db.session.add(Audit(actor=u.id if u else None,event=event)); db.session.commit()
def roles(*allowed):
 def dec(f):
  @wraps(f)
  def run(*a,**kw):
   u=current()
   if not u or u.role not in allowed: audit('access_denied'); abort(403)
   return f(u,*a,**kw)
  return run
 return dec
def permitted(u,v):
 return u.role in ('staff','admin') or v.patient==u.id or bool(Link.query.filter_by(owner=u.id,member=v.patient,accepted=True).first())
def page(template, **kw):
 return render_template(template, viewer=current(), **kw)

def can_pay(u,v):
 return u.role=='client' and (v.patient==u.id or bool(Link.query.filter_by(owner=u.id,member=v.patient,accepted=True).first()))
@app.route('/register',methods=['GET','POST'])
def register():
 if request.method=='POST':
  login=request.form['login'].strip(); pw=request.form['password']; phone=request.form['phone']
  if not 3<=len(login)<=80 or not 12<=len(pw.encode())<=72 or len(phone)>40 or User.query.filter_by(login=login).first(): abort(400)
  db.session.add(User(login=login,password=bcrypt.generate_password_hash(pw).decode(),phone=cipher.encrypt(phone.encode()),role='client')); 
  try: db.session.commit()
  except IntegrityError: db.session.rollback(); abort(409)
  return redirect('/login')
 return page('register.html')
@app.route('/login',methods=['GET','POST'])
def login():
 if request.method=='POST':
  u=User.query.filter_by(login=request.form['login']).first()
  if not u or not 1<=len(request.form['password'].encode())<=72 or not bcrypt.check_password_hash(u.password,request.form['password']): audit('login_failed'); abort(401)
  old=db.session.get(LoginSession,hashlib.sha256(session.get('sid','').encode()).hexdigest())
  if old: db.session.delete(old)
  session.clear(); token=secrets.token_hex(32); session['sid']=token; db.session.add(LoginSession(token=hashlib.sha256(token.encode()).hexdigest(),user_id=u.id,expires=datetime.now().timestamp()+3600)); db.session.commit(); audit('login'); return redirect('/')
 return page('login.html')
@app.post('/logout')
def logout():
 s=db.session.get(LoginSession,hashlib.sha256(session.get('sid','').encode()).hexdigest())
 if s: db.session.delete(s); db.session.commit()
 session.clear(); return redirect('/')
@app.get('/')
def home():
 u=current()
 if not u: return page('home.html')
 q=Visit.query
 if u.role=='client': q=q.filter(Visit.patient.in_([u.id]+[l.member for l in Link.query.filter_by(owner=u.id,accepted=True)]))
 return page('dashboard.html',u=u,visits=q.order_by(Visit.id.desc()).limit(100).all(),incoming=Link.query.filter_by(member=u.id,accepted=False).all(),links=Link.query.filter(db.or_(Link.owner==u.id,Link.member==u.id)).all())
@app.post('/visit')
@roles('client')
def create(u):
 service=request.form['service']; prices={'Вызов врача':2500,'Консультация':1500}
 if service not in prices: abort(400)
 db.session.add(Visit(patient=u.id,service=service,amount=prices[service])); db.session.commit(); audit('visit_created'); return redirect('/')
@app.get('/visit/<int:id>')
@roles('client','staff','admin')
def detail(u,id):
 v=db.get_or_404(Visit,id)
 if not permitted(u,v): audit('object_denied'); abort(403)
 return page('detail.html',v=v,u=u,allow_pay=can_pay(u,v))
@app.post('/pay/<int:id>')
@roles('client')
def pay(u,id):
 v=db.get_or_404(Visit,id)
 if not can_pay(u,v): audit('payment_denied'); abort(403)
 if not v.paid:
  v.paid=True; db.session.add(Audit(actor=u.id,event=f'demo_payment visit={v.id} patient={v.patient}')); db.session.commit()
 return redirect('/visit/'+str(id))
@app.post('/complete/<int:id>')
@roles('staff','admin')
def complete(u,id):
 v=db.get_or_404(Visit,id); v.status='completed'; db.session.commit(); return redirect('/')
@app.post('/link')
@roles('client')
def link(u):
 member=request.form.get('member',type=int); target=db.session.get(User,member) if member else None
 if not target or target.role!='client' or member==u.id: abort(400)
 if not db.session.get(Link,(u.id,member)): db.session.add(Link(owner=u.id,member=member)); db.session.commit()
 return redirect('/')
@app.post('/accept/<int:owner>')
@roles('client')
def accept(u,owner):
 l=db.get_or_404(Link,(owner,u.id)); l.accepted=True; db.session.commit(); audit('link_accepted'); return redirect('/')
@app.post('/revoke/<int:owner>/<int:member>')
@roles('client')
def revoke(u,owner,member):
 if u.id not in (owner,member): audit('object_denied'); abort(403)
 l=db.get_or_404(Link,(owner,member)); db.session.delete(l); db.session.commit(); audit('link_revoked'); return redirect('/')
@app.get('/audit')
@roles('admin')
def audit_view(u):
 return page('audit.html',events=Audit.query.order_by(Audit.id.desc()).limit(200).all())
@app.after_request
def security_headers(response):
 response.headers['Content-Security-Policy']="default-src 'self'; style-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
 response.headers['X-Content-Type-Options']='nosniff'
 response.headers['Referrer-Policy']='no-referrer'
 response.headers['Cache-Control']='no-store'
 return response
@app.cli.command('seed')
def seed():
 db.create_all()
 if User.query.count(): raise RuntimeError('Use an empty database')
 pw=bcrypt.generate_password_hash(os.environ['DEMO_PASSWORD']).decode()
 for i in range(1,103): db.session.add(User(login=f'user{i}',password=pw,role='admin' if i==102 else 'staff' if i==101 else 'client',phone=cipher.encrypt(f'test-{i}'.encode())))
 db.session.flush()
 for i in range(5000): db.session.add(Visit(patient=i%100+1,service='Вызов врача' if i%2 else 'Консультация',amount=2500 if i%2 else 1500,status='completed' if i%3==0 else 'new',paid=i%4==0))
 db.session.commit()
