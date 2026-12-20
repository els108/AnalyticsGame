# Shooter Lakehouse

Учебное хранилище телеметрии онлайн-шутера. Игровые данные хранятся в MinIO в формате Parquet, снапшотами управляет Apache Iceberg, SQL выполняет Trino. Каталог работает в памяти и автоматически регистрирует таблицы из сохранённых метаданных Iceberg.

## Запуск

В каталоге проекта с запущенным Docker выполните:

```sh
docker compose up -d --wait --wait-timeout 180
```

- [Дашборды](http://localhost:8000) — обзор, аудитория, удержание, вовлечённость и монетизация.
- [Trino](http://localhost:8080) — интерфейс движка и история запросов. Выполнение SQL — через CLI ниже или JDBC с каталогом `lake` и схемой `shooter`.
- [MinIO Console](http://localhost:9001) — локальные демонстрационные учётные данные `shooter-local` и `local-demo-password`. Порты и данные входа можно переопределить через `.env.example`.

```sh
docker compose exec trino trino --execute "SHOW TABLES FROM lake.shooter"
docker compose exec trino trino --execute "SELECT count(*) FROM lake.shooter.fact_events"
python src/verify.py
docker compose down
```

В Windows для проверки можно использовать `py -3.12 src/verify.py`. При изменении SQL-порта задайте `TRINO_URL` с адресом Trino. MinIO сохраняет объекты в томе `warehouse`. При запуске Compose импортирует готовые объекты из `data/warehouse`, затем поднимает каталог по `data/catalog.json`. Spark запускается только при явной генерации.

## Соответствие заданию

| Требование | Файл или компонент | Проверка |
|---|---|---|
| Окружение Docker Compose | `docker-compose.yml` | `docker compose up -d --wait` |
| DDL восьми таблиц | `iceberg/sql/01_schema.sql` | `SHOW TABLES FROM lake.shooter` |
| Генератор и загрузка | `src/behaviour_model.py`, `iceberg/run.py` | Отдельный Compose-проект для генерации |
| Дневная витрина | `iceberg/sql/02_mart.sql` | Каждый ключ `(dt,user_id)` уникален |
| Метрики | `sql/03_daily.sql` … `sql/06_churn.sql` | `src/verify.py` сравнивает Trino и CSV |
| Результаты и проверки | `results/`, `src/verify.py` | Строки, бизнес-метрики, SQL-план |
| Пять дашбордов | `results/index.html`, шаблон `web/dashboard.html` | Даты, графики, CSV, переключение экранов |

## Воспроизведение набора

Сначала остановите обычный стек, чтобы освободить порты, либо переопределите порты в окружении. Для новой генерации используйте новое имя Compose-проекта и пустой путь `LAKE_EXPORT` (по умолчанию `data/generated`).

```sh
docker compose -p shooter-generate run --build --rm generate
docker compose -p shooter-generate run --rm export
docker compose -p shooter-generate down
```

Результат включает `warehouse/`, `catalog.json` и `results/`. Эти три части образуют единый срез. Размещайте их вместе при замене демонстрационного набора. Параметры генератора `LAKE_USERS`, `LAKE_DAYS`, `LAKE_SEED`. Опциональный `TARGET_GIB` повышает плотность телеметрии до требуемого размера. Для больших наборов храните архив отдельно от исходного кода.

[Архитектура, формулы и подготовка к защите](docs/defense.md).
