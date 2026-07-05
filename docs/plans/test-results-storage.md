# Хранение результатов HW-тестов и интеграция с Jira

> **Статус:** черновик для обсуждения  
> **Дата:** 2026-07-04  
> **Контекст:** Jira Cloud, MinIO/S3 доступен, прогоны с lab PC (ручной запуск)

Документ описывает варианты централизованного хранения результатов pytest/Allure,
разделение по устройствам и прогонам, интеграцию с Jira. Реализация **не начата**.

---

## Открытые вопросы для обсуждения

- [ ] Retention: сколько дней хранить прогоны в MinIO (90 / 180 / без лимита)?
- [ ] Кто имеет доступ к bucket (только QA / вся команда HW)?
- [ ] Обязателен ли `--jira-issue` при каждом прогоне или только для релизных проверок?
- [ ] Нужен ли allure-docker-service (веб-UI с history) или достаточно static HTML в MinIO?
- [ ] Бюджет/интерес к Xray Cloud или Allure TestOps?
- [ ] Формат `device_id`: как сейчас (`cbu1.1_19`, `025`) — зафиксировать в README?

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
      allure-report.tar.gz
      report.tar.gz
      logs/test.log
      pytest-junit.xml
```

**metadata.json:**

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

## Варианты реализации

### A — только локальный архив (1–2 дня)

Wrapper `scripts/run_hw_tests.sh`:

1. Архив `allure-results/` → `artifacts/local/<device_id>/<run_id>/`
2. Очистка рабочих папок
3. pytest + allure generate + копирование report/logs

**Плюсы:** быстро, без инфры. **Минусы:** нет общего доступа, Jira вручную.

### B — MinIO как хранилище (рекомендуется)

Upload после прогона, bucket `cbu-hw-tests`, lifecycle 90d, просмотр через static hosting или presigned URL.

**Плюсы:** централизовано, несколько lab PC. **Минусы:** скрипт upload + ACL.

### C — Allure-сервер

| Инструмент | Когда |
|------------|-------|
| Allure TestOps | enterprise + Jira sync, платно |
| allure-docker-service | self-hosted UI + history, бесплатно |
| GitLab Pages | если прогоны в CI |

### D — Jira Cloud

| Решение | Комментарий |
|---------|-------------|
| Xray / Zephyr Scale | formal test management, платно |
| Custom REST | comment + attachment + ссылка на MinIO, дёшево |

### E — ReportPortal / PostgreSQL

Избыточно на старте при наличии MinIO + metadata.json.

---

## Несколько прогонов на одном устройстве

**Принцип:** рабочие папки перезаписываются, архив в MinIO — нет.

| Где | Перезапись? |
|-----|-------------|
| `allure-results/`, `allure-report/`, `report/`, `logs/` локально | Да (каждый прогон) |
| MinIO `device_id=.../run_id=.../` | **Нет** — каждый прогон = новый каталог |

```
device_id=cbu1.1_19/
  run_id=2026-07-03T200000Z/
  run_id=2026-07-03T232800Z/
  run_id=2026-07-04T091500Z/
```

**Allure trends:** цепочка `history/` **per device_id** — копируется из последнего архива перед `allure generate`, сохраняется в новый `run_id/`.

**Просмотр истории:**

| Уровень | Где |
|---------|-----|
| Один прогон | `.../run_id=.../allure-report/` |
| Список прогонов | index по metadata.json (Фаза 2) |
| Trends | history per device_id |

---

## Дорожная карта (черновик)

### Фаза 1 — прогон + MinIO

- [ ] `scripts/run_hw_tests.sh` (`--device-id`, `--jira-issue`, markers)
- [ ] Upload в MinIO, `metadata.json`, `--junitxml`
- [ ] Allure history per device_id

### Фаза 2 — просмотр

- [ ] Static hosting / presigned URL
- [ ] Index-страница прогонов per device_id

### Фаза 3 — Jira

- [ ] `publish_to_jira.py` (comment + attachment + link)
- [ ] Оценка Xray / TestOps

---

## Оценка трудозатрат

| Фаза | Срок |
|------|------|
| Фаза 1 | 2–4 дня |
| Фаза 2 | 1–2 дня |
| Фаза 3 | 1–2 дня |
| Xray / TestOps | недели + лицензия |

---

## Что не делать на старте

- Не копить прогоны в один `allure-results/` без очистки
- Не перезаписывать `report/` без архивации
- Не подключать TM-плагины до стабильного upload pipeline
- Не строить БД, пока MinIO + metadata.json достаточно
