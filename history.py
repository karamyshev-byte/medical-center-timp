"""Демонстрационное расписание для заявок без врача и даты."""
import argparse
from datetime import timedelta
from sqlalchemy import text
from app import app, db, Doctor, Visit, Audit, moscow


def fill(apply=False):
    doctors = Doctor.query.order_by(Doctor.id).all()
    if not doctors:
        raise RuntimeError('Сначала запустите upgrade.py.')
    rows = (Visit.query.filter(Visit.starts_at.is_(None), Visit.doctor_id.is_(None),
            Visit.confirmed_by.is_(None), Visit.status.in_(['new','completed']),
            Visit.demo_schedule.is_(False)).order_by(Visit.id.desc()).all())
    print('Заявок без врача и времени для заполнения:', len(rows))
    by_doctor, by_patient = set(), set()
    for patient, doctor, stamp in db.session.query(Visit.patient, Visit.doctor_id, Visit.starts_at).filter(Visit.starts_at.isnot(None)):
        by_doctor.add((doctor, stamp))
        by_patient.add((patient, stamp))
    end = moscow().replace(hour=17, minute=30, second=0, microsecond=0) - timedelta(days=1)
    for i, v in enumerate(rows):
        doctor = doctors[i % len(doctors)]
        n = i // len(doctors)
        while True:
            stamp = end - timedelta(days=n//18, minutes=30*(n%18))
            if (doctor.id, stamp) not in by_doctor and (v.patient, stamp) not in by_patient:
                break
            n += 1
        by_doctor.add((doctor.id, stamp))
        by_patient.add((v.patient, stamp))
        if i < 3:
            print(f'№ {v.id} — {doctor.name}, {stamp:%d.%m.%Y %H:%M} МСК')
        if apply:
            v.doctor_id, v.starts_at, v.demo_schedule = doctor.id, stamp, True
    if apply and rows:
        db.session.add(Audit(event=f'demo_history assigned={len(rows)}'))
    return len(rows)


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--apply', action='store_true')
    mode.add_argument('--undo', action='store_true')
    args = parser.parse_args()
    with app.app_context(), db.session.begin():
        url = db.engine.url
        if url.get_backend_name() != 'postgresql' or url.host not in ('localhost','127.0.0.1','::1') or url.database != 'medical':
            raise SystemExit('Разрешена только локальная учебная база medical.')
        if args.apply or args.undo:
            db.session.execute(text('LOCK TABLE visit IN SHARE ROW EXCLUSIVE MODE'))
        if args.undo:
            count = Visit.query.filter_by(demo_schedule=True).update(
                dict(starts_at=None, doctor_id=None, demo_schedule=False))
            if count:
                db.session.add(Audit(event=f'demo_history cleared={count}'))
            print('Удалено учебных назначений:', count)
        else:
            fill(args.apply)
            if not args.apply:
                print('Предпросмотр. Ничего не изменено. Для сохранения укажите --apply.')
    if args.apply or args.undo:
        print('Изменения сохранены.')


if __name__ == '__main__':
    main()
