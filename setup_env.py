"""Создание локальной конфигурации для новой установки, без встроенных паролей."""
from getpass import getpass
from pathlib import Path
from secrets import token_hex, token_urlsafe
from urllib.parse import quote

from cryptography.fernet import Fernet


def main():
    path = Path(__file__).resolve().with_name('.env')
    if path.exists():
        raise SystemExit('.env уже существует. Настройки не изменены.')
    password = getpass('Пароль роли medical в PostgreSQL: ')
    if not password:
        raise SystemExit('Пароль не может быть пустым.')
    url = f'postgresql+psycopg2://medical:{quote(password, safe="")}@127.0.0.1:5432/medical'
    values = {
        'SECRET_KEY': token_hex(32),
        'FERNET_KEY': Fernet.generate_key().decode(),
        'DATABASE_URL': url,
        'DEMO_PASSWORD': token_urlsafe(24),
        'DEMO_STAFF_PASSWORD': token_urlsafe(24),
        'DEMO_ADMIN_PASSWORD': token_urlsafe(24),
        'LOCAL_HTTP': '1',
    }
    # Режим x запрещает перезапись даже при одновременном запуске скриптов.
    with path.open('x', encoding='utf-8') as file:
        file.write(''.join(f'{key}={value}\n' for key, value in values.items()))
    print('Создан локальный .env. Не публикуйте его. Пароли учебных ролей находятся в DEMO_*PASSWORD.')


if __name__ == '__main__':
    main()
