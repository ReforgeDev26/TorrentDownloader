import threading

torrents = {}
torrents_lock = threading.Lock()
storage_lock = threading.Lock()


def add(tid, record):
    with torrents_lock:
        torrents[tid] = record


def get(tid):
    with torrents_lock:
        return torrents.get(tid)


def pop(tid):
    with torrents_lock:
        return torrents.pop(tid, None)


def restore(tid, record):
    with torrents_lock:
        torrents[tid] = record


def list_items():
    with torrents_lock:
        return list(torrents.items())


def count():
    with torrents_lock:
        return len(torrents)


def find_by_info_hash(info_hash):
    with torrents_lock:
        for t in torrents.values():
            if t.get('info_hash') == info_hash:
                return t
    return None