import os
import time
import shutil
import logging
import threading

import libtorrent as lt

import config
import helpers
import storage

logger = logging.getLogger(__name__)

_session = None
_session_lock = threading.Lock()


class TorrentError(Exception):
    pass


class DuplicateTorrentError(TorrentError):
    pass


class QueueFullError(TorrentError):
    pass


class TorrentNotFoundError(TorrentError):
    pass


class HandleInvalidError(TorrentError):
    pass


def get_session():
    global _session
    with _session_lock:
        if _session is None:
            settings = {
                'listen_interfaces': '0.0.0.0:6881',
                'alert_queue_size': config.ALERT_QUEUE_SIZE,
            }
            if config.ACTIVE_DOWNLOADS:
                settings['active_downloads'] = config.ACTIVE_DOWNLOADS
            if config.ACTIVE_SEEDS:
                settings['active_seeds'] = config.ACTIVE_SEEDS
            if config.ACTIVE_LIMIT:
                settings['active_limit'] = config.ACTIVE_LIMIT
            if config.DOWNLOAD_RATE_LIMIT:
                settings['download_rate_limit'] = config.DOWNLOAD_RATE_LIMIT
            if config.UPLOAD_RATE_LIMIT:
                settings['upload_rate_limit'] = config.UPLOAD_RATE_LIMIT

            ses = None
            try:
                ses = lt.session(settings)
            except Exception:
                logger.warning('Не удалось создать сессию с интерфейсом, fallback', exc_info=True)

            if ses is None:
                try:
                    ses = lt.session()
                except Exception:
                    logger.exception('Не удалось создать fallback-сессию libtorrent')
                    raise RuntimeError('libtorrent session creation failed')

            if ses is None:
                raise RuntimeError('libtorrent session is None')

            try:
                if hasattr(ses, 'apply_settings'):
                    ses.apply_settings(settings)
            except Exception:
                logger.exception('apply_settings failed')

            try:
                ses.listen_on(6881, 6891)
            except Exception:
                logger.exception('listen_on failed')

            _session = ses
        return _session


def alert_pump():
    ses = get_session()
    while True:
        try:
            ses.pop_alerts()
        except Exception:
            logger.exception('alert_pump failed')
        time.sleep(config.ALERT_PUMP_INTERVAL)


def prepare_torrent_info(torrent_path):
    try:
        info = lt.torrent_info(torrent_path)
    except Exception as e:
        raise TorrentError(f'Не удалось разобрать .torrent: {e}') from e
    if info.num_files() == 0:
        raise TorrentError('Торрент не содержит файлов')
    return info


def _reserved_bytes():
    items = storage.list_items()
    reserved = 0
    for tid, t in items:
        handle = t.get('handle')
        total = t.get('total', 0)
        try:
            if handle is not None and handle.is_valid():
                st = handle.status()
                reserved += max(0, total - st.total_done)
            else:
                reserved += total
        except Exception:
            reserved += total
    return reserved


def start_download(info, save_path):
    helpers.ensure_dirs()
    try:
        os.makedirs(save_path, exist_ok=True)
    except OSError as e:
        raise TorrentError(f'Не удалось создать папку загрузки: {e}') from e

    required = info.total_size()
    try:
        free = shutil.disk_usage(save_path).free
    except OSError:
        free = None

    if free is not None:
        reserved = _reserved_bytes()
        if required * 1.1 + reserved > free:
            raise TorrentError('Недостаточно места на диске')

    ses = get_session()
    handle = ses.add_torrent({'ti': info, 'save_path': save_path})
    if not handle.is_valid():
        raise TorrentError('handle невалиден после add_torrent')
    return handle


def register_torrent(tid, torrent_path, save_path):
    with storage.storage_lock:
        max_total = config.max_total_torrents()
        if max_total and storage.count() >= max_total:
            raise QueueFullError('Достигнут лимит торрентов: очередь переполнена')

        info = prepare_torrent_info(torrent_path)
        info_hash = str(info.info_hash())

        if storage.find_by_info_hash(info_hash) is not None:
            raise DuplicateTorrentError('Этот торрент уже добавлен')

        handle = start_download(info, save_path)
        try:
            storage.add(tid, {
                'handle': handle,
                'name': info.name(),
                'total': info.total_size(),
                'info_hash': info_hash,
                'save_path': save_path,
            })
        except Exception:
            try:
                get_session().remove_torrent(handle, 0)
            except Exception:
                pass
            raise
        return handle, info


def _build_entry(tid, record):
    entry = {
        'tid': tid,
        'name': record.get('name', ''),
        'total': record.get('total', 0),
        'state': 'Недоступен',
        'progress': 0,
        'download_rate': 0,
        'upload_rate': 0,
        'done': 0,
        'peers': 0,
        'seeds': 0,
        'paused': False,
        'has_metadata': False,
        'error': None,
    }
    try:
        handle = record['handle']
        if handle.is_valid():
            st = handle.status()
            entry.update({
                'state': helpers.state_name(st),
                'progress': round(st.progress * 100, 2),
                'download_rate': st.download_rate,
                'upload_rate': st.upload_rate,
                'done': st.total_done,
                'peers': st.num_peers,
                'seeds': st.num_seeds,
                'paused': getattr(st, 'paused', False),
                'has_metadata': getattr(st, 'has_metadata', True),
                'error': helpers.extract_error(st),
            })
        else:
            entry['error'] = 'handle invalid'
    except Exception as e:
        logger.exception('status failed for %s', tid)
        entry['error'] = str(e)
    return entry


def get_status(tid):
    t = storage.get(tid)
    if not t:
        raise TorrentNotFoundError('not found')

    handle = t['handle']
    if not handle.is_valid():
        raise HandleInvalidError('handle invalid')

    st = handle.status()
    err = helpers.extract_error(st)

    return {
        'name': t['name'],
        'state': helpers.state_name(st),
        'progress': round(st.progress * 100, 2),
        'download_rate': st.download_rate,
        'upload_rate': st.upload_rate,
        'total': t['total'],
        'done': st.total_done,
        'peers': st.num_peers,
        'seeds': st.num_seeds,
        'paused': getattr(st, 'paused', False),
        'has_metadata': getattr(st, 'has_metadata', True),
        'error': err,
    }


def get_torrents_overview():
    items = storage.list_items()

    counts = {
        'total': len(items),
        'active': 0,
        'queued': 0,
        'paused': 0,
    }

    result = []
    for tid, t in items:
        entry = _build_entry(tid, t)

        state = entry['state']
        if entry['paused']:
            counts['paused'] += 1
        elif state == 'В очереди':
            counts['queued'] += 1
        else:
            counts['active'] += 1

        result.append(entry)

    overall_total = sum(e.get('total', 0) or 0 for e in result)
    overall_done = sum(e.get('done', 0) or 0 for e in result)
    overall_progress = (
        round(min(100.0, (overall_done / overall_total) * 100.0), 2)
        if overall_total > 0 else 0.0
    )

    limits = {
        'active_downloads': config.ACTIVE_DOWNLOADS,
        'active_seeds': config.ACTIVE_SEEDS,
        'active_limit': config.ACTIVE_LIMIT,
        'max_queued': config.MAX_QUEUED,
        'max_total': config.max_total_torrents(),
    }

    return {
        'torrents': result,
        'limits': limits,
        'counts': counts,
        'overall': {
            'total': overall_total,
            'done': overall_done,
            'progress': overall_progress,
        },
    }


def set_paused(tid, paused):
    t = storage.get(tid)
    if not t:
        raise TorrentNotFoundError('not found')

    handle = t['handle']
    if not handle.is_valid():
        raise HandleInvalidError('handle invalid')

    if paused:
        if hasattr(handle, 'pause'):
            handle.pause()
        else:
            handle.set_flags(lt.torrent_flags.paused)
    else:
        if hasattr(handle, 'resume'):
            handle.resume()
        else:
            handle.unset_flags(lt.torrent_flags.paused)


def cancel_torrent(tid, delete_files=True):
    t = storage.pop(tid)
    if not t:
        return False

    handle = t['handle']
    ses = get_session()
    save_path = t.get('save_path') or config.DOWNLOAD_FOLDER

    try:
        removed = False
        if handle.is_valid():
            try:
                save_path = handle.status().save_path or save_path
            except Exception:
                pass
            flags = lt.options_t.delete_files if delete_files else 0
            ses.remove_torrent(handle, flags)
            removed = True
        else:
            removed = True

        if removed and delete_files:
            helpers.safe_rmtree(save_path)
    except Exception:
        logger.exception('cancel: remove_torrent failed for %s', tid)
        storage.restore(tid, t)
        return False

    torrent_file = os.path.join(config.UPLOAD_FOLDER, tid + '.torrent')
    try:
        if os.path.exists(torrent_file):
            os.remove(torrent_file)
    except OSError:
        logger.exception('cancel: не удалось удалить .torrent %s', tid)

    return True