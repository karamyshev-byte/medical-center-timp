CREATE VIEW visit_metrics AS SELECT service,status,paid,count(*) AS total,sum(amount) AS amount FROM visit GROUP BY service,status,paid;
-- Предоставить SELECT на visit_metrics отдельной роли аналитика, не на исходные таблицы.
