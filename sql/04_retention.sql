-- Сначала обрабатываем активность, затем считаем удержание для каждого дня от D0 до D30.
WITH RECURSIVE horizons(n) AS (SELECT 0 UNION ALL SELECT n+1 FROM horizons WHERE n<30),  -- Создаём числа от 0 до 30. Начинаем с 0 и прибавляем 1, пока не дойдём до 30.
users AS MATERIALIZED (  -- Готовим промежуточный список игроков, которых будем учитывать.
 SELECT user_id,date(registered_at) cohort FROM dim_users  -- Берём ID игрока и дату регистрации без времени. Эту дату называем cohort.
 WHERE NOT is_bot AND NOT is_test AND registered_at<:cutoff  -- Исключаем ботов, тестовые аккаунты и регистрации на границе среза или позже.
), cohorts AS (SELECT cohort,count(*) cohort_size FROM users GROUP BY cohort),  -- Считаем размер каждой когорты. Учитываем все подходящие регистрации, даже без сессий.
activity AS MATERIALIZED (  -- Готовим список активных дней каждого игрока.
 SELECT u.user_id,u.cohort,cast(julianday(a.dt)-julianday(u.cohort) AS INTEGER) age  -- Вычитаем дату регистрации из даты активности. Получаем день жизни age, например 7 для D7.
 FROM users u JOIN agg_user_daily a USING(user_id)  -- Соединяем игроков с витриной по user_id. В витрине одна строка на игрока за активный день.
 WHERE a.dt>=u.cohort AND a.dt<date(:cutoff)  -- Берём активность с дня регистрации включительно до границы среза, не включая дату самой границы.
), classic AS MATERIALIZED (  -- Готовим числитель для Classic Retention.
 SELECT cohort,age,count(*) cnt FROM activity WHERE age<=30 GROUP BY cohort,age  -- Для каждой когорты считаем, сколько игроков было активно ровно на D0, D1 и так далее до D30.
), last_visit AS (SELECT user_id,cohort,max(age) age FROM activity GROUP BY user_id,cohort),  -- Для каждого игрока находим последний день активности. Если он играл на D2 и D10, остаётся D10.
last_counts AS MATERIALIZED (SELECT cohort,age,count(*) cnt FROM last_visit GROUP BY cohort,age),  -- Считаем, у скольких игроков каждой когорты последний заход был на каждом дне жизни.
counts AS (  -- Собираем размер когорты и оба числителя для каждого дня n.
 SELECT c.cohort,c.cohort_size,h.n,coalesce(x.cnt,0) classic_users,  -- Берём дату, размер когорты, день n и число активных ровно на Dn. Если таких нет, ставим 0.
 coalesce((SELECT sum(cnt) FROM last_counts l WHERE l.cohort=c.cohort AND l.age>=h.n),0) rolling_users  -- Суммируем игроков, чей последний визит был на Dn или позже. Каждый такой игрок учитывается один раз.
 FROM cohorts c CROSS JOIN horizons h LEFT JOIN classic x ON x.cohort=c.cohort AND x.age=h.n  -- Создаём все 31 день для каждой когорты. LEFT JOIN сохраняет дни без вернувшихся игроков.
)  -- Завершаем промежуточные расчёты.
SELECT cohort,cohort_size,n,  -- Выводим дату регистрации, размер когорты и день жизни.
 CASE WHEN date(cohort,'+'||n||' days')<date(:cutoff) THEN 1.0*classic_users/cohort_size END classic_retention,  -- Если Dn уже наблюдался, делим число игравших ровно на Dn на размер когорты. Иначе получаем NULL.
 CASE WHEN date(cohort,'+'||n||' days')<date(:cutoff) THEN 1.0*rolling_users/cohort_size END rolling_retention,  -- Если Dn уже наблюдался, делим число игравших на Dn или позже на размер когорты. Иначе получаем NULL.
 CASE WHEN date(cohort,'+'||n||' days')<date(:cutoff) THEN 1.0-1.0*classic_users/cohort_size END classic_churn,  -- Classic Churn — 1 минус Classic Retention. Это доля игроков, не игравших ровно на Dn.
 CASE WHEN date(cohort,'+'||n||' days')<date(:cutoff) THEN 1.0-1.0*rolling_users/cohort_size END rolling_churn  -- Rolling Churn — 1 минус Rolling Retention. Это доля игроков без визита от Dn до конца среза.
FROM counts ORDER BY cohort,n;  -- Сортируем строки по дате регистрации, а внутри каждой когорты — от D0 до D30.
