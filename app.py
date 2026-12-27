import os
import uuid
import logging
import threading

from flask import Flask, render_template, request, jsonify

import config
import helpers
import downloader


logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
)

app = Flask(__name__)
app.config['UPLOAD_FOLDER'] = config.UPLOAD_FOLDER
app.config['DOWNLOAD_FOLDER'] = config.DOWNLOAD_FOLDER
app.config['MAX_CONTENT_LENGTH'] = config.MAX_CONTENT_LENGTH

helpers.ensure_dirs()


def _cleanup_upload(path, save_path):
    try:
        if path and os.path.exists(path):
            os.remove(path)
    except OSError:
        app.logger.exception('Не удалось удалить .torrent после ошибки')
    if save_path:
        helpers.safe_rmtree(save_path)


@app.route('/')
def index():
    return render_template('index.html')


@app.route('/upload', methods=['POST'])
def upload():
    f = request.files.get('torrent')
    if not f or not f.filename or not f.filename.lower().endswith('.torrent'):
        return 'Нужен файл .torrent', 400

    try:
        f.stream.seek(0, os.SEEK_END)
        size = f.stream.tell()
        f.stream.seek(0)
    except Exception:
        return 'Не удалось прочитать файл', 400

    if size == 0 or size > config.MAX_TORRENT_SIZE:
        return 'Некорректный размер файла', 400

    try:
        head = f.stream.read(1)
        f.stream.seek(0)
    except Exception:
        return 'Не удалось прочитать файл', 400
    if head != b'd':
        return 'Файл не похож на .torrent', 400

    tid = uuid.uuid4().hex
    path = os.path.join(config.UPLOAD_FOLDER, tid + '.torrent')
    save_path = os.path.join(config.DOWNLOAD_FOLDER, tid)

    try:
        helpers.ensure_dirs()
        os.makedirs(save_path, exist_ok=True)
        f.save(path)
    except Exception as e:
        app.logger.exception('Не удалось сохранить .torrent')
        _cleanup_upload(path, save_path)
        return f'Не удалось сохранить файл: {e}', 500

    try:
        _, info = downloader.register_torrent(tid, path, save_path)
    except downloader.DuplicateTorrentError as e:
        _cleanup_upload(path, save_path)
        return str(e), 409
    except downloader.QueueFullError as e:
        _cleanup_upload(path, save_path)
        return str(e), 429
    except downloader.TorrentError as e:
        _cleanup_upload(path, save_path)
        return f'Ошибка: {e}', 400
    except Exception as e:
        app.logger.exception('Ошибка добавления торрента')
        _cleanup_upload(path, save_path)
        return f'Ошибка: {e}', 400

    return render_template('index.html', torrent_id=tid, name=info.name())


@app.route('/torrents')
def list_torrents():
    return jsonify(downloader.get_torrents_overview())


@app.route('/progress/<tid>')
def progress(tid):
    if not helpers.is_valid_tid(tid):
        return jsonify({'error': 'bad id'}), 400

    try:
        return jsonify(downloader.get_status(tid))
    except downloader.TorrentNotFoundError:
        return jsonify({'error': 'not found'}), 404
    except downloader.HandleInvalidError:
        return jsonify({'error': 'handle invalid'}), 410
    except Exception as e:
        app.logger.exception('progress failed for %s', tid)
        return jsonify({'error': str(e)}), 500


def _torrent_action(tid, action):
    if not helpers.is_valid_tid(tid):
        return jsonify({'ok': False, 'error': 'bad id'}), 400

    try:
        downloader.set_paused(tid, action == 'pause')
        return jsonify({'ok': True})
    except downloader.TorrentNotFoundError:
        return jsonify({'ok': False, 'error': 'not found'}), 404
    except downloader.HandleInvalidError:
        return jsonify({'ok': False, 'error': 'handle invalid'}), 410
    except Exception:
        app.logger.exception('%s failed for %s', action, tid)
        return jsonify({'ok': False, 'error': 'internal'}), 500


@app.route('/pause/<tid>', methods=['POST'])
def pause_torrent(tid):
    return _torrent_action(tid, 'pause')


@app.route('/resume/<tid>', methods=['POST'])
def resume_torrent(tid):
    return _torrent_action(tid, 'resume')


@app.route('/cancel/<tid>', methods=['POST'])
def cancel(tid):
    if not helpers.is_valid_tid(tid):
        return jsonify({'ok': False, 'error': 'bad id'}), 400
    try:
        ok = downloader.cancel_torrent(tid)
    except Exception:
        app.logger.exception('cancel crashed for %s', tid)
        return jsonify({'ok': False, 'error': 'internal'}), 500
    return jsonify({'ok': ok}), (200 if ok else 404)


def _wants_json():
    return request.path.startswith((
        '/progress', '/cancel', '/upload', '/torrents', '/pause', '/resume'
    ))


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
    helpers.ensure_dirs()
    threading.Thread(target=downloader.alert_pump, daemon=True).start()
    app.run(threaded=True, debug=False, use_reloader=False)