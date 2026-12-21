# Shooter Lakehouse

Полный набор из релиза **v1.2.0-java** содержит **10,08 ГБ Parquet (9,39 ГиБ)**, 68 066 206 синтетических события и 100 000 пользователей за 120 дней. Архивы включают Parquet, снапшоты Iceberg, манифесты, указатели каталога и результаты SQL.

## Скачать и запустить полный набор

1. Скачайте и распакуйте исходный код [релиза v1.2.0-java](https://github.com/els108/AnalyticsGame/releases/tag/v1.2.0-java) или клонируйте репозиторий.
2. Запустите Docker. В каталоге проекта выполните следующую команду (Python 3.11+).

~~~powershell
py -3.12 src/start_full.py --analytics all
~~~

В Linux и macOS используйте `python3 src/start_full.py --analytics all`. Запуск хранилища и дашборда доступен через ту же команду без `--analytics all`. Скрипт скачивает архивы базового набора и дополнения по одному, проверяет SHA-256, распаковывает их в `data/generated` и запускает Compose. Если скачивание прервалось, повторите команду. Уже распакованные части сохранятся. Для скачивания без Docker добавьте `--download-only`.

После запуска откройте [дашборд](http://localhost:8000). SQL выполняется в Trino на порту 8080. При переносе копии проекта на другой компьютер можно перенести и папку `data/generated`; тогда скрипт использует локальный набор. Оставьте около **20 ГБ свободного места** под распакованные файлы, том MinIO и образы Docker.

Для проверки полноразмерного набора в PowerShell установите путь к отчётам:

~~~powershell
$env:LAKE_REPORTS = './data/generated/results'
py -3.12 src/verify.py
~~~

Чтобы заново сохранить EXPLAIN полного запроса в локальные отчёты, добавьте `--save-plan` к команде проверки.

## Java-приложение и хранилище

~~~mermaid
flowchart TD
    G["Python и Spark · подготовка данных, 10,08 ГБ"] --> S["Iceberg REST + MinIO · Parquet"]
    A["Java Analytics · агрегация, метрики, проверки, инспекция"] --> J["Trino JDBC"]
    A --> I["Iceberg Java API"]
    J --> T["Trino"]
    T --> S
    I --> S
    D["DBeaver · EXPLAIN ANALYZE"] --> T
~~~

| Команда | Что делает |
|---|---|
| `aggregate` | Считает витрину по игроку и дню через Trino JDBC и сохраняет `agg_user_daily.csv` |
| `metrics` | Выполняет четыре SQL-отчёта и сохраняет CSV |
| `validate` | Проверяет объём Parquet, заполненность восьми таблиц, ключи и совпадение пересчитанной витрины |
| `inspect` | Читает ID снапшота, список манифестов, партиции, объём и число записей напрямую через Iceberg Java API |
| `explain` | Запускает сохранённый запрос с тремя соединениями и сохраняет текст плана |

`py -3.12 src/start_full.py --analytics all` выполняет агрегацию, метрики, проверку и инспекцию. Отчёты Java складываются в `data/java-reports`. Вместо `all` можно запустить любую команду из таблицы. Для инспекции одной таблицы в запущенном проекте используйте `docker compose -p shooter-full run --rm analytics inspect fact_events`. Если имя проекта задано в `.env`, используйте его.

## Архитектура хранения

Учебное хранилище телеметрии онлайн-шутера. Игровые данные хранятся в MinIO в формате Parquet, снапшотами управляет Apache Iceberg, SQL выполняет Trino. Каталог работает в памяти и автоматически регистрирует таблицы из сохранённых метаданных Iceberg.

## Быстрый запуск на демонаборе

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

В Windows для проверки можно использовать `py -3.12 src/verify.py`. При изменении SQL-порта задайте `TRINO_URL` с адресом Trino. MinIO сохраняет объекты в томе `warehouse`. При запуске Compose импортирует готовые объекты из каталога объектов, заданного в `.env`, затем регистрирует таблицы по файлу `catalog.json`. Spark запускается только при явной генерации.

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

Результат включает `warehouse/`, `catalog.json` и `results/`. Эти три части образуют единый срез. Размещайте их вместе при замене демонстрационного набора. Параметры генератора `LAKE_USERS`, `LAKE_DAYS`, `LAKE_SEED`. Параметр `TARGET_GB=10` задаёт порог в 10 000 000 000 байт. Параметр `TARGET_GIB` доступен для задания порога в ГиБ. Для больших наборов храните архив отдельно от исходного кода.

[Архитектура, формулы и подготовка к защите](docs/defense.md).
