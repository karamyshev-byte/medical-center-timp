"""Настройка локального HTTPS. Сертификаты не попадают в проект."""
from pathlib import Path
import os
import shutil
import subprocess


def files():
    base = Path(os.getenv('LOCALAPPDATA') or Path.home()) / 'MedicalCenter' / 'tls'
    return base / 'localhost.pem', base / 'localhost-key.pem'


def main():
    mk = shutil.which('mkcert')
    if not mk:
        raise SystemExit('Установите mkcert командой winget install -e --id FiloSottile.mkcert и перезапустите PyCharm.')
    cert, key = files()
    cert.parent.mkdir(parents=True, exist_ok=True)
    print('mkcert установит локальный корневой сертификат. Используйте только на личном учебном компьютере.')
    print('Никому не передавайте rootCA-key.pem или localhost-key.pem.')
    if input('Для продолжения введите YES: ').strip() != 'YES':
        raise SystemExit('Установка отменена.')
    subprocess.run([mk, '-install'], check=True)
    subprocess.run([mk, '-cert-file', str(cert), '-key-file', str(key),
                    'localhost', '127.0.0.1', '::1'], check=True)
    print('Сертификат создан. Перезапустите браузер и запустите run_https.py.')


if __name__ == '__main__':
    main()
