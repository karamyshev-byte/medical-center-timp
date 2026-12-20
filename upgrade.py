"""Идемпотентное обновление PostgreSQL 3.1 → 4 без удаления строк."""
from app import app, db, doctors_seed, Visit
from sqlalchemy import inspect, text

if __name__ == '__main__':
    with app.app_context():
        if db.engine.dialect.name != 'postgresql':
            raise SystemExit('Обновление предназначено для PostgreSQL.')
        with db.engine.begin() as conn:
            if not {'user','visit','link','login_session','audit'} <= set(inspect(conn).get_table_names()):
                raise SystemExit('Проверьте DATABASE_URL. Для пустой БД используйте flask --app app seed.')
            db.metadata.create_all(conn)
            conn.execute(text('ALTER TABLE link ADD COLUMN IF NOT EXISTS can_pay boolean NOT NULL DEFAULT false'))
            for field in ('doctor_id integer REFERENCES doctor(id)',
                          'confirmed_by integer REFERENCES "user"(id)',
                          'starts_at timestamp without time zone',
                          'demo_schedule boolean NOT NULL DEFAULT false'):
                conn.execute(text('ALTER TABLE visit ADD COLUMN IF NOT EXISTS ' + field))
            for idx in Visit.__table__.indexes:
                idx.create(conn, checkfirst=True)
        doctors_seed()
        db.session.commit()
        print('Схема v4.1 готова. Заявок сохранено:', Visit.query.count())
