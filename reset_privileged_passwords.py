"""Однократная локальная смена паролей всех текущих staff/admin без изменения БД-схемы."""
import os
from getpass import getpass
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError


def main():
    load_dotenv(Path(__file__).resolve().with_name('.env'))
    url = make_url(os.environ['DATABASE_URL'])
    if (url.get_backend_name() != 'postgresql' or url.host not in ('127.0.0.1', 'localhost', '::1')
            or url.database != 'medical' or url.username != 'medical'):
        raise SystemExit('Разрешена только локальная учебная PostgreSQL medical (роль medical).')
    from app import app, db, User, LoginSession, Audit, bcrypt, Recovery
    with app.app_context():
        try:
            identity = db.session.execute(text('SELECT current_database(), current_user')).one()
            if tuple(identity) != ('medical', 'medical'):
                raise SystemExit('Подключение не к ожидаемой базе или роли.')
            users = User.query.filter(User.role.in_(['staff', 'admin'])).order_by(User.id).all()
            if not users:
                raise SystemExit('Привилегированные аккаунты не найдены.')
            print('Будут изменены пароли:')
            for user in users:
                print(f'  ID {user.id}: {user.login!r} ({user.role})')
            if input('Продолжить? Введите YES: ') != 'YES':
                raise SystemExit('Отменено. Изменений нет.')
            used = {os.getenv('DEMO_PASSWORD', '')}
            updates = []
            for user in users:
                while True:
                    password = getpass(f'Новый пароль для ID {user.id} ({user.role}): ')
                    if (not 16 <= len(password) or len(password.encode()) > 72
                            or password in used or bcrypt.check_password_hash(user.password, password)):
                        print('Нужен новый уникальный пароль: не менее 16 символов, не более 72 байт, не общий DEMO_PASSWORD.')
                        continue
                    if password != getpass('Повторите пароль: '):
                        print('Пароли не совпали.')
                        continue
                    used.add(password)
                    updates.append((user, bcrypt.generate_password_hash(password).decode()))
                    break
            revoked = 0
            for user, hashed in updates:
                user.password = hashed
                Recovery.query.filter_by(user_id=user.id).delete()
                revoked += LoginSession.query.filter_by(user_id=user.id).delete(synchronize_session=False)
                db.session.add(Audit(actor=None, event=f'local_password_reset user={user.id}'))
            db.session.commit()
            print(f'Пароли обновлены: {len(updates)}. Старые серверные сессии удалены: {revoked}.')
            print('Заявки и семейные связи не изменялись. Войдите заново с новыми паролями.')
        except (KeyboardInterrupt, EOFError):
            db.session.rollback()
            raise SystemExit('\nОтменено. Пароли не изменены.')
        except SQLAlchemyError:
            db.session.rollback()
            raise SystemExit('Ошибка PostgreSQL. Изменения не сохранены. Проверьте подключение.')


if __name__ == '__main__':
    main()
