import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

UPLOAD_FOLDER = os.path.join(BASE_DIR, 'uploads')
DOWNLOAD_FOLDER = os.path.join(BASE_DIR, 'downloads')

MAX_TORRENT_SIZE = 5 * 1024 * 1024  # 5 МБ
MAX_CONTENT_LENGTH = MAX_TORRENT_SIZE + 1024 * 1024

# --- libtorrent: активные торренты ---

# Сколько торрентов могут скачиваться одновременно
ACTIVE_DOWNLOADS = 3

# Сколько торрентов могут раздаваться одновременно
ACTIVE_SEEDS = 3

# Общий лимит активных торрентов (скачивание + раздача)
# 0 — не задавать (используется значение libtorrent по умолчанию)
ACTIVE_LIMIT = 5

# --- Очередь ---

# Сколько торрентов могут одновременно стоять в очереди сверх активных
# 0 — очередь не ограничивать
MAX_QUEUED = 10

# --- Служебное ---

ALERT_QUEUE_SIZE = 2000
ALERT_PUMP_INTERVAL = 0.5

# Лимиты скорости (байт/с), 0 — без ограничения
DOWNLOAD_RATE_LIMIT = 0
UPLOAD_RATE_LIMIT = 0


def max_total_torrents():
    """Итоговый лимит торрентов: активные + очередь. 0 — без ограничения."""
    total = (ACTIVE_LIMIT or 0) + (MAX_QUEUED or 0)
    return total if total > 0 else 0