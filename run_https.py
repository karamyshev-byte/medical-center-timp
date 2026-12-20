"""Локальный HTTPS-стенд на 127.0.0.1:5443; ключи и .env не меняются."""
import os

# До импорта Flask-приложения; значение имеет приоритет над .env.
os.environ['LOCAL_HTTP'] = '0'
from app import app, start_timer

if __name__ == '__main__':
    if not app.config['SESSION_COOKIE_SECURE']:
        raise SystemExit('Secure-cookie не включён, запуск отменён.')
    from setup_https import files
    cert, key = files()
    if not (cert.is_file() and key.is_file()):
        raise SystemExit('Не найден сертификат. Выполните python setup_https.py по инструкции README.md.')
    print('HTTPS: https://127.0.0.1:5443')
    start_timer()
    app.run(host='127.0.0.1', port=5443, ssl_context=(str(cert), str(key)), debug=False, use_reloader=False)
