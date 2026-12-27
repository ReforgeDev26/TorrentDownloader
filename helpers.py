import os
import re
import shutil
import logging

import libtorrent as lt

import config

logger = logging.getLogger(__name__)

TID_RE = re.compile(r'^[0-9a-f]{32}$')


def is_valid_tid(tid):
    return bool(TID_RE.fullmatch(tid or ''))


def ensure_dirs():
    for folder in (config.UPLOAD_FOLDER, config.DOWNLOAD_FOLDER):
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError as e:
            logger.exception('Не удалось создать папку %s', folder)
            raise RuntimeError(f'Не удалось создать папку {folder}: {e}') from e


def safe_rmtree(path):
    """Удаляет каталог только если он находится внутри downloads/."""
    if not path:
        return
    try:
        root = os.path.realpath(config.DOWNLOAD_FOLDER)
        rp = os.path.realpath(path)
        if rp == root or not rp.startswith(root + os.sep):
            logger.warning('Отказ удалять путь вне downloads: %s', path)
            return
        if os.path.isdir(rp):
            shutil.rmtree(rp, ignore_errors=True)
    except Exception:
        logger.exception('safe_rmtree failed for %s', path)


def extract_error(st):
    errc = getattr(st, 'errc', None)
    if errc is not None:
        try:
            val = errc.value() if callable(getattr(errc, 'value', None)) else getattr(errc, 'value', None)
            if val not in (None, 0):
                msg = errc.message() if callable(getattr(errc, 'message', None)) else str(errc)
                if msg and 'object at 0x' not in msg:
                    return msg
        except Exception:
            pass

    err = getattr(st, 'error', None)
    if err:
        if isinstance(err, str):
            if err.strip():
                return err.strip()
        else:
            try:
                val = err.value() if callable(getattr(err, 'value', None)) else getattr(err, 'value', None)
                if val not in (None, 0):
                    msg = err.message() if callable(getattr(err, 'message', None)) else str(err)
                    if msg and 'object at 0x' not in msg:
                        return msg
            except Exception:
                pass

    return None


def state_name(st):
    if getattr(st, 'paused', False):
        return 'На паузе'
    if getattr(st, 'is_seeding', False):
        return 'Раздача'
    if getattr(st, 'is_finished', False):
        return 'Завершено'

    mapping = {
        lt.torrent_status.queued_for_checking: 'В очереди',
        lt.torrent_status.checking_files: 'Проверка',
        lt.torrent_status.downloading_metadata: 'Получение метаданных',
        lt.torrent_status.downloading: 'Скачивание',
        lt.torrent_status.finished: 'Завершено',
        lt.torrent_status.seeding: 'Раздача',
        lt.torrent_status.allocating: 'Выделение места',
    }

    state = getattr(st, 'state', None)
    if state in mapping:
        return mapping[state]

    raw = str(state)
    if '.' in raw:
        raw = raw.rsplit('.', 1)[-1]
    str_mapping = {
        '0': 'В очереди',
        '1': 'Проверка',
        '2': 'Получение метаданных',
        '3': 'Скачивание',
        '4': 'Завершено',
        '5': 'Раздача',
        '6': 'Выделение места',
        'queued': 'В очереди',
        'checking_files': 'Проверка',
        'downloading_metadata': 'Получение метаданных',
        'downloading': 'Скачивание',
        'finished': 'Завершено',
        'seeding': 'Раздача',
        'allocating': 'Выделение места',
    }
    return str_mapping.get(raw, raw)