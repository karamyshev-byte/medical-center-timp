from pathlib import Path
import os
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

load_dotenv(Path(__file__).with_name('.env'))
url = os.getenv('DATABASE_URL')
if not url:
    raise SystemExit('DATABASE_URL отсутствует. Запустите setup_env.py.')
engine = create_engine(url, connect_args={'connect_timeout': 5})
try:
    with engine.connect() as conn:
        name, user, version = conn.execute(text('SELECT current_database(), current_user, version()')).one()
        print(f'Подключение успешно: база {name}, пользователь {user}')
        print(version)
        if name != 'medical' or user != 'medical':
            raise SystemExit('Неожиданная база или роль. Проверьте .env.')
except SQLAlchemyError:
    raise SystemExit('Ошибка подключения. Проверьте службу PostgreSQL, порт, имя базы и пароль в .env.')
finally:
    engine.dispose()
