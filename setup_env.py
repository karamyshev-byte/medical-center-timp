from pathlib import Path
from secrets import token_hex, token_urlsafe
from cryptography.fernet import Fernet
p=Path('.env')
if p.exists(): raise SystemExit('.env уже существует')
p.write_text(f'SECRET_KEY={token_hex(32)}\nFERNET_KEY={Fernet.generate_key().decode()}\nDATABASE_URL=postgresql+psycopg2://medical:medical_local@127.0.0.1:5432/medical\nDEMO_PASSWORD={token_urlsafe(18)}\nLOCAL_HTTP=1\n',encoding='utf-8')
print('Создан .env; пароль учебных пользователей указан в DEMO_PASSWORD')
