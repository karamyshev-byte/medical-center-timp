# Архитектура

Браузер → Flask → SQLAlchemy → PostgreSQL. Сервер проверяет аутентификацию, роль и право на конкретный объект. DataLens получает только обезличенные агрегаты через отдельное представление с правами чтения.

## Проектная модель данных

```mermaid
erDiagram
    USER ||--o{ VISIT : creates
    USER ||--o{ FAMILY_LINK : requests
    USER ||--o{ FAMILY_LINK : confirms
    USER ||--o{ LOGIN_SESSION : owns
    USER o|--o{ AUDIT : triggers
    SERVICE ||--o{ VISIT : describes
    VISIT ||--o| PAYMENT : has
```

| Таблица | Основные поля |
|---|---|
| user | id PK, login UNIQUE, password_hash, role, phone_encrypted |
| family_link | requester_id FK, member_id FK, status; составной PK |
| service | id PK, name, price, active |
| visit | id PK, patient_id FK, service_id FK, status, amount, created_at |
| payment | id PK, visit_id FK UNIQUE, amount, status, created_at |
| login_session | token_hash PK, user_id FK, expires_at |
| audit | id PK, actor_id FK nullable, event, created_at |

Суммы хранятся в целых копейках. Внешние ключи обеспечивают ссылочную целостность. Запрещается связь пользователя с самим собой. Журнал не содержит паролей, ключей и телефонов. Это целевая схема; реализация и миграции будут добавлены на следующих этапах.
