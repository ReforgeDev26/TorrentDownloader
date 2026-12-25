import os
import re
import uuid
import shutil
import logging
import threading

from flask import Flask, render_template, request, jsonify

import libtorrent as lt


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MAX_TORRENT_SIZE = 5 * 1024 * 1024  # 5 МБ

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
)

app = Flask(__name__)
app.config['UPLOAD_FOLDER'] = os.path.join(BASE_DIR, 'uploads')
app.config['DOWNLOAD_FOLDER'] = os.path.join(BASE_DIR, 'downloads')
app.config['MAX_CONTENT_LENGTH'] = MAX_TORRENT_SIZE + 1024 * 1024  # запас на multipart

for folder in (app.config['UPLOAD_FOLDER'], app.config['DOWNLOAD_FOLDER']):
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError as e:
        app.logger.error('Не удалось создать папку %s: %s', folder, e)
        raise

torrents = {}
torrents_lock = threading.Lock()

TID_RE = re.compile(r'^[0-9a-f]{32}$')


def make_session():
    ses = None
    try:
        ses = lt.session({'listen_interfaces': '0.0.0.0:6881'})
    except Exception:
        app.logger.warning('Не удалось создать сессию с интерфейсом, fallback', exc_info=True)

    if ses is None:
        try:
            ses = lt.session()
        except Exception:
            app.logger.exception('Не удалось создать fallback-сессию libtorrent')
            raise RuntimeError('libtorrent session creation failed')

    if ses is None:
        raise RuntimeError('libtorrent session is None')

    # Для fallback-сессии явно задаём порты
    try:
        ses.listen_on(6881, 6891)
    except Exception:
        app.logger.exception('listen_on failed')

    return ses


def state_name(st):
    if getattr(st, 'is_seeding', False):
        return 'Раздача'
    if getattr(st, 'is_finished', False):
        return 'Завершено'

    # Новые версии libtorrent: enum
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

    # Старые версии: строка/число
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


def start_download(torrent_path, save_path):
    try:
        info = lt.torrent_info(torrent_path)
    except Exception as e:
        raise RuntimeError(f'Не удалось разобрать .torrent: {e}') from e

    if info.num_files() == 0:
        raise RuntimeError('Торрент не содержит файлов')

    required = info.total_size()
    try:
        free = shutil.disk_usage(save_path).free
    except OSError:
        free = None
    if free is not None and required * 1.1 > free:
        raise RuntimeError('Недостаточно места на диске')

    ses = None
    try:
        ses = make_session()
        handle = ses.add_torrent({'ti': info, 'save_path': save_path})
        if not handle.is_valid():
            raise RuntimeError('handle невалиден после add_torrent')
        return ses, handle, info
    except Exception:
        if ses is not None:
            try:
                del ses
            except Exception:
                pass
        raise


@app.route('/')
def index():
    return render_template('index.html')


@app.route('/upload', methods=['POST'])
def upload():
    f = request.files.get('torrent')
    if not f or not f.filename or not f.filename.lower().endswith('.torrent'):
        return 'Нужен файл .torrent', 400

    # Проверка размера до сохранения
    try:
        f.stream.seek(0, os.SEEK_END)
        size = f.stream.tell()
        f.stream.seek(0)
    except Exception:
        return 'Не удалось прочитать файл', 400

    if size == 0 or size > MAX_TORRENT_SIZE:
        return 'Некорректный размер файла', 400

    # Магический байт bencode-словаря
    try:
        head = f.stream.read(1)
        f.stream.seek(0)
    except Exception:
        return 'Не удалось прочитать файл', 400
    if head != b'd':
        return 'Файл не похож на .torrent', 400

    tid = uuid.uuid4().hex
    path = os.path.join(app.config['UPLOAD_FOLDER'], tid + '.torrent')

    try:
        f.save(path)
    except OSError as e:
        app.logger.exception('Не удалось сохранить .torrent')
        return f'Не удалось сохранить файл: {e}', 500

    ses = handle = None
    try:
        ses, handle, info = start_download(path, app.config['DOWNLOAD_FOLDER'])

        # Проверка дубликата по info_hash
        info_hash = str(info.info_hash())
        with torrents_lock:
            for existing in torrents.values():
                if existing.get('info_hash') == info_hash:
                    # чистим свежесозданное
                    try:
                        ses.remove_torrent(handle, 0)
                    except Exception:
                        pass
                    try:
                        os.remove(path)
                    except OSError:
                        pass
                    return 'Этот торрент уже добавлен', 409

            torrents[tid] = {
                'ses': ses,
                'handle': handle,
                'name': info.name(),
                'total': info.total_size(),
                'info_hash': info_hash,
            }
    except Exception as e:
        app.logger.exception('Ошибка добавления торрента')
        if handle is not None and ses is not None:
            try:
                ses.remove_torrent(handle, 0)
            except Exception:
                pass
        if ses is not None:
            try:
                del ses
            except Exception:
                pass
        try:
            if os.path.exists(path):
                os.remove(path)
        except OSError:
            app.logger.exception('Не удалось удалить .torrent после ошибки')
        return f'Ошибка: {e}', 400

    return render_template('index.html', torrent_id=tid, name=info.name())


@app.route('/progress/<tid>')
def progress(tid):
    if not TID_RE.fullmatch(tid):
        return jsonify({'error': 'bad id'}), 400

    with torrents_lock:
        t = torrents.get(tid)
    if not t:
        return jsonify({'error': 'not found'}), 404

    try:
        handle = t['handle']
        if not handle.is_valid():
            return jsonify({'error': 'handle invalid'}), 410
        st = handle.status()
    except Exception as e:
        app.logger.exception('progress failed for %s', tid)
        return jsonify({'error': str(e)}), 500

    err = getattr(st, 'error', None) or getattr(st, 'errc', None)
    return jsonify({
        'name': t['name'],
        'state': state_name(st),
        'progress': round(st.progress * 100, 2),
        'download_rate': st.download_rate,
        'upload_rate': st.upload_rate,
        'total': t['total'],
        'done': st.total_done,
        'peers': st.num_peers,
        'seeds': st.num_seeds,
        'paused': getattr(st, 'paused', False),
        'has_metadata': getattr(st, 'has_metadata', True),
        'error': str(err) if err else None,
    })


def cancel_torrent(tid, delete_files=True):
    with torrents_lock:
        t = torrents.pop(tid, None)
    if not t:
        return False

    handle = t['handle']
    ses = t['ses']

    save_path = app.config['DOWNLOAD_FOLDER']
    try:
        if handle.is_valid():
            try:
                save_path = handle.status().save_path or save_path
            except Exception:
                pass

            flags = lt.options_t.delete_files if delete_files else 0
            ses.remove_torrent(handle, flags)

            if delete_files and os.path.isdir(save_path):
                if os.path.realpath(save_path) != os.path.realpath(app.config['DOWNLOAD_FOLDER']):
                    shutil.rmtree(save_path, ignore_errors=True)
    except Exception:
        app.logger.exception('cancel: remove_torrent failed for %s', tid)
        # возвращаем запись, чтобы можно было повторить
        with torrents_lock:
            torrents[tid] = t
        return False

    torrent_file = os.path.join(app.config['UPLOAD_FOLDER'], tid + '.torrent')
    try:
        if os.path.exists(torrent_file):
            os.remove(torrent_file)
    except OSError:
        app.logger.exception('cancel: не удалось удалить .torrent %s', tid)

    return True


@app.route('/cancel/<tid>', methods=['POST'])
def cancel(tid):
    if not TID_RE.fullmatch(tid):
        return jsonify({'ok': False, 'error': 'bad id'}), 400
    try:
        ok = cancel_torrent(tid)
    except Exception:
        app.logger.exception('cancel crashed for %s', tid)
        return jsonify({'ok': False, 'error': 'internal'}), 500
    return jsonify({'ok': ok}), (200 if ok else 404)


# ---------- Глобальные обработчики ----------

def _wants_json():
    return request.path.startswith(('/progress', '/cancel', '/upload'))


@app.errorhandler(404)
def not_found(e):
    if _wants_json():
        return jsonify({'error': 'not found'}), 404
    return render_template('index.html'), 404


@app.errorhandler(413)
def too_large(e):
    return ('Файл слишком большой', 413) if not _wants_json() else (jsonify({'error': 'too large'}), 413)


@app.errorhandler(500)
def server_error(e):
    app.logger.exception('unhandled error')
    if _wants_json():
        return jsonify({'error': 'internal server error'}), 500
    return 'Внутренняя ошибка', 500


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True, use_reloader=False)