# TorrentDownloader

![Python](https://img.shields.io/badge/Python-3.8%2B-blue?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3.x-black?logo=flask&logoColor=white)
![libtorrent](https://img.shields.io/badge/libtorrent-2.x-green)
![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)


Веб-приложение на Python (Flask + libtorrent) для загрузки и отслеживания `.torrent` файлов через браузер. Подходит для работы на домашнем сервере.

| Светлая тема | Тёмная тема |
|--------------|-------------|
| ![Главная страница, светлая тема](screenshots/light.png) | ![Главная страница, тёмная тема](screenshots/dark.png) |

## Возможности

- Загрузка `.torrent` файлов через веб-интерфейс (лимит 5 МБ)
- Базовая валидация `.torrent` (bencode-заголовок, наличие файлов)
- Проверка свободного места на диске перед началом загрузки
- Защита от дубликатов по `info_hash`
- Отслеживание прогресса в реальном времени (скорость, пиры, сиды, статус)
- Отмена загрузки и удаление скачанных файлов
- Поддержка светлой/тёмной темы (файл `theme.js`)

## Структура проекта

```text
TorrentDownloader/
├── downloads/            # Скачанные файлы (создаётся автоматически)
├── uploads/              # Временные .torrent файлы (создаётся автоматически)
├── static/
│   ├── css/
│   │   └── style.css
│   └── js/
│       ├── progress.js
│       └── theme.js
├── templates/
│   └── index.html
├── app.py                # Основной сервер Flask
├── requirements.txt      # Зависимости Python
└── README.md
```

## Требования

- Python 3.8+
- `libtorrent` (может требовать отдельной установки в зависимости от ОС)

## Установка и запуск

1. Клонируйте репозиторий:

```bash
git clone https://github.com/ReforgeDev26/TorrentDownloader.git
cd TorrentDownloader
```

2. Создайте и активируйте виртуальное окружение:

```bash
python -m venv venv
# Windows:
venv\Scripts\activate
# Linux / macOS:
source venv/bin/activate
```

3. Установите зависимости:

```bash
pip install -r requirements.txt
```

> **Примечание:** Если `pip install libtorrent` не находит пакет, установите его через системный пакетный менеджер или готовый wheel:
> - Ubuntu/Debian: `sudo apt install python3-libtorrent`
> - macOS: `brew install libtorrent`
> - Windows: используйте wheel с [python-libtorrent](https://github.com/arvidn/libtorrent/releases)

4. Запустите приложение:

```bash
python app.py
```

5. Откройте в браузере:

```text
http://127.0.0.1:5000
```

## API (кратко)

| Метод | Маршрут | Описание |
|-------|---------|----------|
| `GET` | `/` | Главная страница |
| `POST` | `/upload` | Загрузка `.torrent` файла |
| `GET` | `/progress/<tid>` | JSON со статусом загрузки |
| `POST` | `/cancel/<tid>` | Отмена и удаление загрузки |

### `POST /upload`

Принимает `multipart/form-data` с полем `torrent` (файл `.torrent`).

- **200** — HTML главной страницы с `torrent_id` и `name`
- **400** — нет файла / неверное расширение / некорректный размер / не bencode / нет файлов внутри / нет места на диске
- **409** — торрент с таким `info_hash` уже добавлен
- **413** — превышен `MAX_CONTENT_LENGTH`
- **500** — ошибка сохранения файла

### `GET /progress/<tid>`

Возвращает JSON:

```json
{
  "name": "ubuntu-24.04.iso",
  "state": "Скачивание",
  "progress": 42.15,
  "download_rate": 1048576,
  "upload_rate": 0,
  "total": 6081740800,
  "done": 2563244032,
  "peers": 12,
  "seeds": 4,
  "paused": false,
  "has_metadata": true,
  "error": null
}
```

Коды ответа:

- **200** — статус загрузки
- **400** — невалидный `tid` (не 32 hex-символа)
- **404** — торрент не найден
- **410** — handle стал невалидным
- **500** — внутренняя ошибка

### `POST /cancel/<tid>`

Останавливает загрузку, удаляет скачанные файлы и `.torrent` из `uploads/`.

- **200** — `{"ok": true}`
- **400** — невалидный `tid`
- **404** — торрент не найден
- **500** — внутренняя ошибка

## Безопасность и продакшен

- Встроенный сервер Flask (`app.run`) предназначен **только для разработки**.
- Для продакшена используйте WSGI-сервер (например, Gunicorn или Waitress) и reverse-proxy (Nginx).
- В приложении **нет аутентификации** — не выставляйте его в открытый интернет без дополнительной защиты.
- Лимит размера загрузки задаётся через `MAX_TORRENT_SIZE` в `app.py` (по умолчанию 5 МБ).

## 📝 Лицензия


Этот проект распространяется под лицензией MIT. Подробнее в файле LICENSE.
