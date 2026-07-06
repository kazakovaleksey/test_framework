# Хранение результатов HW-тестов и интеграция с Jira

> **Статус:** черновик для обсуждения (не реализовано)  
> **Дата:** 2026-07-07  
> **Контекст:** Jira Cloud, MinIO/S3, ручные прогоны с lab PC, `--device-id`

**Основной вариант:** MinIO для blobs + индекс metadata (ndjson/SQLite) + Reports Portal для фильтров + static Allure HTML на прогон + Jira REST.

## Чеклист для обсуждения

- [ ] Retention в MinIO: 90 / 180 дней / без лимита?
- [ ] Reports Portal: FastAPI или только static HTML + JS?
- [ ] Обязателен ли `--jira-issue` при каждом прогоне?
- [ ] Кто имеет доступ к bucket и Portal?
- [ ] Нужен ли Allure TestOps / Xray позже?

## План реализации (todo)

- [ ] Схема `metadata.json` с `tests[]` из junit (фильтры NVMe, power_reboot)
- [ ] `scripts/run_hw_tests` + `extract_run_metadata.py` + allure generate
- [ ] Upload в MinIO (`mc`) по `device_id/run_id/`
- [ ] `update_runs_index.py` → `runs_index.ndjson`
- [ ] Reports Portal (FastAPI) — фильтры device / marker / failed / test name
- [ ] nginx или MinIO static для `allure-report/index.html`
- [ ] Allure history per `device_id`
- [ ] `publish_to_jira.py` — Jira Cloud REST

---

## Текущее состояние

Сейчас артефакты разрозненны и перезаписываются:

| Артефакт | Где | Проблема |
|----------|-----|----------|
| Allure raw | `allure-results/` | накапливаются старые прогоны, смешиваются устройства |
| Allure HTML | `allure-report/` | перегенерируется, history только если вручную копировать `history/` (README) |
| HTML-сводки | `report/*_{device_id}.html` | перезапись в рамках сессии, нет истории |
| Лог | `logs/test.log` | один файл на последний прогон |

Идентификатор устройства уже есть: `--device-id` в `fixtures/config.py`.

```mermaid
flowchart LR
  subgraph today [Сейчас]
    pytest --> allureResults[allure-results]
    pytest --> reportDir[report/]
    pytest --> logFile[logs/test.log]
    allureResults --> allureGen[allure generate]
    allureGen --> allureReport[allure-report]
  end
```

---

## Целевая модель (рекомендуемая)

**Run** — одна сессия pytest:

```
run_id = 2026-07-03T232800Z   # UTC timestamp
device_id = cbu1.1_19         # из --device-id
active_cbu = cbu2_0           # из config/host.yaml
```

**Канонический путь в S3/MinIO:**

```
s3://<bucket>/cbu-hw-tests/
  device_id=<device_id>/
    run_id=<run_id>/
      metadata.json
      allure-results.tar.gz
      allure-report/            # static HTML
      report.tar.gz
      logs/test.log
      junit.xml
```

**metadata.json** (минимум):

```json
{
  "device_id": "cbu1.1_19",
  "active_cbu": "cbu2_0",
  "started_at": "2026-07-03T20:26:09Z",
  "finished_at": "2026-07-03T20:29:04Z",
  "pytest_markers": "throughput",
  "git_commit": "f02bbae",
  "passed": 12,
  "failed": 1,
  "skipped": 0,
  "jira_issue": "HWP-1234",
  "report_url": "https://minio.../presigned-or-public-url"
}
```

```mermaid
flowchart TB
  subgraph local [Локальный прогон]
    archive[archive previous run]
    clean[clean allure-results]
    pytest[pytest --device-id --alluredir]
    gen[allure generate]
    pack[pack artifacts + metadata.json]
  end
  subgraph storage [S3 MinIO]
    s3[(bucket cbu-hw-tests)]
  end
  subgraph view [Просмотр]
    static[Static Allure HTML via MinIO or nginx]
    jira[Jira Cloud issue comment + attachment]
  end
  archive --> clean --> pytest --> gen --> pack --> s3
  s3 --> static
  s3 --> jira
```

---

## Варианты реализации (от простого к полному)

### Вариант A — только локальный архив

Wrapper `scripts/run_tests.sh`: архив в `artifacts/local/<device_id>/<run_id>/`, очистка, pytest, allure.

### Вариант B — MinIO (рекомендуется)

Upload после прогона, bucket `cbu-hw-tests`, `mc` / aws cli, static hosting или nginx.

### Вариант C — Allure-сервер

Allure TestOps (платно), allure-docker-service (self-hosted), GitLab Pages.

### Вариант D — Jira

Xray / Zephyr (платно) или `publish_to_jira.py` (REST API v3).

### Вариант E — ReportPortal / PostgreSQL

На старте избыточно при MinIO + metadata.

---

## Несколько прогонов на одном устройстве

**Принцип:** рабочие папки перезаписываются, архив в MinIO — нет.

```
s3://cbu-hw-tests/device_id=cbu1.1_19/
  run_id=2026-07-03T200000Z/
  run_id=2026-07-03T232800Z/
  run_id=2026-07-04T091500Z/
```

Allure `history/` — отдельная цепочка **per device_id**.

---

# Детальная архитектура: S3/MinIO + метаданные + просмотр

## Три слоя

```mermaid
flowchart TB
  subgraph layer1 [Слой1 Хранилище blobs]
    minio[(MinIO bucket)]
    minio --> allureHtml[allure-report per run]
    minio --> logs[logs report tar]
  end
  subgraph layer2 [Слой2 Индекс метаданных]
    metaPerRun[metadata.json per run]
    globalIndex[runs_index.ndjson или SQLite]
    metaPerRun --> globalIndex
  end
  subgraph layer3 [Слой3 Просмотр]
    portal[Reports Portal]
    allureUi[Allure static HTML]
    jira[Jira Cloud]
    portal -->|ссылка| allureUi
    portal --> jira
  end
  layer1 --> layer2 --> layer3
```

| Слой | Что это | Роль |
|------|---------|------|
| **MinIO** | файлы: Allure HTML, логи, tar | blob-хранилище |
| **Индекс** | metadata.json + сводный индекс | «база» для поиска |
| **Портал** | веб-приложение | фильтры + ссылки на Allure |

**Allure — не сервер и не БД.** Это готовый HTML одного прогона. Allure TestOps не обязателен.

---

## «База данных» отчётов

### Уровень 1: metadata.json

```json
{
  "run_id": "2026-07-03T232800Z",
  "device_id": "cbu1.1_19",
  "active_cbu": "cbu2_0",
  "started_at": "2026-07-03T20:26:09Z",
  "markers": ["throughput", "destructive"],
  "jira_issue": "HWP-1234",
  "summary": { "passed": 12, "failed": 1, "skipped": 0 },
  "tests": [
    {
      "nodeid": "tests/throughput/test_nvme_multiflow.py::test_nvme_multiflow_fio[...]",
      "name": "test_nvme_multiflow_fio",
      "file": "tests/throughput/test_nvme_multiflow.py",
      "markers": ["throughput", "destructive", "long"],
      "outcome": "failed",
      "duration_sec": 109.6
    },
    {
      "nodeid": "tests/power/test_akip_power_reboot.py::test_akip_power_reboot",
      "name": "test_akip_power_reboot",
      "markers": ["power", "destructive"],
      "outcome": "passed"
    }
  ],
  "artifacts": {
    "allure_report_url": "https://reports.hw.local/.../allure-report/index.html"
  }
}
```

**Источник `tests[]`:** `extract_run_metadata.py` парсит `report/junit.xml` (`pytest --junitxml`).

### Уровень 2: глобальный индекс

- **Старт:** `s3://cbu-hw-tests/_index/runs_index.ndjson`
- **Позже (>1000 прогонов):** SQLite `reports_index.db` (таблицы `runs`, `tests`)

Портал читает индекс, не сканирует весь bucket.

---

## Как просматривать отчёты

### UI 1 — Allure HTML (один прогон)

| Способ | Программа |
|--------|-----------|
| Static hosting | MinIO website или nginx |
| Временная ссылка | `mc share download` |

Генерация: `allure generate` на lab PC.

### UI 2 — Reports Portal (каталог + фильтры)

| Компонент | Технология |
|-----------|------------|
| Backend | Python FastAPI |
| Данные | runs_index.ndjson или SQLite |
| Деплой | Docker на VM рядом с MinIO |

```
Filters: Device [▼]  Marker [power▼]  Failed only [☑]  Test name [nvme___]

| run_id | device | date | pass | fail | markers | Jira | [Allure] [Log] |
```

**Упрощение:** static `index.html` + `runs.json` в MinIO, фильтры на client-side JS.

---

## Примеры фильтров

| Запрос | Реализация |
|--------|------------|
| Все отчёты по устройству | `device_id = 'cbu1.1_19'` |
| Все устройства, тест power_reboot | `tests.name LIKE '%power_reboot%'` или marker `power` |
| NVMe speed провален | `tests.file LIKE '%test_nvme%'` AND `outcome='failed'` |
| Прогоны по Jira | `jira_issue = 'HWP-1234'` |

---

## Через какое приложение ходить в хранилище

| Кто | Задача | Инструмент |
|-----|--------|------------|
| Lab PC | upload | mc / aws cli |
| Админ | просмотр файлов | MinIO Console |
| QA / HW | список, фильтры | Reports Portal |
| Любой | детальный отчёт | браузер → Allure HTML |
| Скрипт | Jira | publish_to_jira.py |

---

## Pipeline по шагам

### Шаг 0 — инфра (один раз)

MinIO bucket + lifecycle 90d → nginx/static → Docker Portal → Jira API token.

### Шаг 1 — прогон (lab PC)

1. `run_id` = UTC timestamp
2. `mc cp` history для device_id
3. Очистка `allure-results/`
4. pytest `--device-id --alluredir --junitxml=report/junit.xml`
5. allure generate
6. python extract_run_metadata.py → metadata.json

### Шаг 2 — upload

1. mc cp --recursive → device_id/run_id/
2. python update_runs_index.py → append в runs_index.ndjson

### Шаг 3 — просмотр

1. Браузер → Portal → фильтры
2. Клик Allure → static HTML
3. Опционально publish_to_jira.py

```mermaid
sequenceDiagram
  participant Eng as Lab PC
  participant Pytest as pytest
  participant Meta as extract_metadata
  participant MC as mc
  participant Portal as Portal
  participant Jira as Jira

  Eng->>Pytest: run_hw_tests
  Pytest->>Meta: junit.xml
  Eng->>MC: upload
  MC->>MC: update index
  Eng->>Jira: publish optional
  Eng->>Portal: browse and filter
```

---

## Дорожная карта

### Фаза 1 — дисциплина прогона (локально + MinIO)

1. Wrapper `scripts/run_hw_tests.sh`
2. metadata.json + junit
3. Upload MinIO
4. Прямые URL Allure

### Фаза 2 — Reports Portal

1. FastAPI + фильтры
2. Index по device_id

### Фаза 3 — Jira Cloud

1. publish_to_jira.py
2. Retention policy

---

## Фазы (оценки)

| Фаза | Содержание | Срок |
|------|------------|------|
| **1** | run_hw_tests + metadata + mc upload + прямые URL Allure | 1 неделя |
| **2** | Reports Portal (фильтры) | 1 неделя |
| **3** | Jira publish + retention | 3–5 дней |
| **4** | SQLite index, nginx, polish | по необходимости |

---

## Файлы в репозитории (план)

```
scripts/run_hw_tests.sh
scripts/extract_run_metadata.py
scripts/upload_run_to_minio.sh
scripts/update_runs_index.py
scripts/publish_to_jira.py
portal/app.py
docs/plans/test-results-storage.md
```

---

## Сравнение: Portal+MinIO vs Allure TestOps

| | Portal + MinIO | Allure TestOps |
|--|----------------|----------------|
| Цена | VM + MinIO | лицензия |
| Фильтр device / failed NVMe | свой индекс tests[] | встроенный |
| Ручные lab-прогоны | хорошо | хорошо |
| Jira | свой скрипт | встроенный |

---

## Что не делать на старте

- Не копить прогоны в один `allure-results/` без очистки
- Не перезаписывать `report/` без архивации
- Не подключать Xray/TestOps до стабильного upload pipeline
- Не строить PostgreSQL, пока MinIO + metadata.json достаточно
