-- Выполнить ТОЛЬКО в базе medical через pgAdmin (Query Tool).
-- Обратимо и безопасно для текущих 5000 заявок: меняется только таблица link.
BEGIN;
ALTER TABLE public.link
    ADD COLUMN IF NOT EXISTS can_pay boolean NOT NULL DEFAULT FALSE;
COMMIT;
-- Подтверждённые ранее семейные связи сохранят право просмотра.
-- Право оплаты необходимо предоставить заново в кабинете владельца данных.
