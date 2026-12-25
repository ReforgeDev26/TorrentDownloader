(function () {
    'use strict';

    const STORAGE_KEY = 'active_torrent_id';

    const statusEl = document.getElementById('status');
    if (!statusEl) return;

    const $ = (name) => document.getElementById(name);
    const nameEl = statusEl.querySelector('h2');

    let stopped = false;
    let timer = null;
    let busy = false;

    function storageGet(key) {
        try {
            return localStorage.getItem(key);
        } catch (e) {
            return null;
        }
    }

    function storageSet(key, value) {
        try {
            localStorage.setItem(key, value);
        } catch (e) { /* ignore */ }
    }

    function storageRemove(key) {
        try {
            localStorage.removeItem(key);
        } catch (e) { /* ignore */ }
    }

    const initialId = (statusEl.dataset.id || '').trim();
    let tid = initialId || (storageGet(STORAGE_KEY) || '').trim();

    // Если пришли с /upload — фиксируем новый активный торрент
    if (initialId) {
        storageSet(STORAGE_KEY, initialId);
        statusEl.hidden = false;
    } else if (tid) {
        // Страница открыта заново — подхватываем сохранённый торрент
        statusEl.dataset.id = tid;
        statusEl.hidden = false;
        if (nameEl) nameEl.textContent = 'Загрузка...';
    } else {
        // Нет активного торрента — не опрашиваем сервер
        statusEl.hidden = true;
        return;
    }

    function fmt(b) {
        if (typeof b !== 'number' || !isFinite(b) || b < 0) b = 0;
        const units = ['B', 'KB', 'MB', 'GB', 'TB'];
        let i = 0;
        while (b >= 1024 && i < units.length - 1) { b /= 1024; i++; }
        return b.toFixed(1) + ' ' + units[i];
    }

    function markStopped(message) {
        stopped = true;
        clearTimeout(timer);
        storageRemove(STORAGE_KEY);

        const stateEl = $('state');
        if (stateEl) stateEl.textContent = message;

        const bar = $('bar');
        if (bar) bar.value = 0;

        const progressEl = $('progress');
        if (progressEl) progressEl.textContent = '0';

        const cancelBtn = $('cancel-btn');
        if (cancelBtn) {
            cancelBtn.disabled = true;
            cancelBtn.textContent = 'Загрузка остановлена';
        }
    }

    function schedule(ms) {
        if (stopped) return;
        clearTimeout(timer);
        timer = setTimeout(poll, ms);
    }

    async function poll() {
        if (stopped || busy) return;
        busy = true;

        try {
            const r = await fetch('/progress/' + encodeURIComponent(tid));

            if (r.status === 404 || r.status === 410 || r.status === 400) {
                markStopped('Торрент не найден');
                busy = false;
                return;
            }

            if (r.ok) {
                const d = await r.json();

                if (nameEl && d.name) nameEl.textContent = d.name;

                const stateEl = $('state');
                if (stateEl) {
                    stateEl.textContent = d.error
                        ? d.state + ' (' + d.error + ')'
                        : d.state;
                }

                const progress = Number(d.progress) || 0;
                const progressEl = $('progress');
                if (progressEl) progressEl.textContent = progress.toFixed(2);

                const bar = $('bar');
                if (bar) bar.value = progress;

                const doneEl = $('done');
                if (doneEl) doneEl.textContent = fmt(d.done);

                const totalEl = $('total');
                if (totalEl) totalEl.textContent = fmt(d.total);

                const downEl = $('down');
                if (downEl) downEl.textContent = fmt(d.download_rate) + '/s';

                const upEl = $('up');
                if (upEl) upEl.textContent = fmt(d.upload_rate) + '/s';

                const peersEl = $('peers');
                if (peersEl) peersEl.textContent = d.peers;

                const seedsEl = $('seeds');
                if (seedsEl) seedsEl.textContent = d.seeds;
            }
        } catch (e) {
           
        }

        busy = false;
        schedule(1000);
    }

    const cancelBtn = $('cancel-btn');
    if (cancelBtn) {
        cancelBtn.addEventListener('click', async () => {
            if (!confirm('Отменить загрузку и удалить скачанные файлы?')) return;

            cancelBtn.disabled = true;
            cancelBtn.textContent = 'Отмена...';

            try {
                const r = await fetch('/cancel/' + encodeURIComponent(tid), {
                    method: 'POST'
                });

                if (r.ok) {
                    stopped = true;
                    clearTimeout(timer);
                    storageRemove(STORAGE_KEY);

                    const stateEl = $('state');
                    if (stateEl) stateEl.textContent = 'Отменено';

                    const bar = $('bar');
                    if (bar) bar.value = 0;

                    const progressEl = $('progress');
                    if (progressEl) progressEl.textContent = '0';

                    const downEl = $('down');
                    if (downEl) downEl.textContent = '0 B/s';

                    const upEl = $('up');
                    if (upEl) upEl.textContent = '0 B/s';

                    cancelBtn.textContent = 'Отменено';
                } else {
                    cancelBtn.disabled = false;
                    cancelBtn.textContent = 'Отменить загрузку';
                    alert('Не удалось отменить (торрент уже не существует?)');
                }
            } catch (e) {
                cancelBtn.disabled = false;
                cancelBtn.textContent = 'Отменить загрузку';
                alert('Ошибка сети: ' + e);
            }
        });
    }

    // При возврате на вкладку — сразу обновляем статус, не ждём таймер
    document.addEventListener('visibilitychange', () => {
        if (!document.hidden && !stopped && !busy) {
            clearTimeout(timer);
            poll();
        }
    });

    window.addEventListener('focus', () => {
        if (!stopped && !busy) {
            clearTimeout(timer);
            poll();
        }
    });

    poll();
})();