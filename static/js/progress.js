(function () {
    'use strict';

    const statusEl = document.getElementById('status');
    if (!statusEl) return;

    const id = statusEl.dataset.id;
    let stopped = false;

    const $ = (name) => document.getElementById(name);

    function fmt(b) {
        const units = ['B', 'KB', 'MB', 'GB', 'TB'];
        let i = 0;
        while (b >= 1024 && i < units.length - 1) { b /= 1024; i++; }
        return b.toFixed(1) + ' ' + units[i];
    }

    async function poll() {
        if (stopped) return;

        try {
            const r = await fetch('/progress/' + id);

            if (r.status === 404) {
                // Торрент отменён (с другого таба/клиента или сервером)
                stopped = true;
                $('state').textContent = 'Отменено';
                $('bar').value = 0;
                $('progress').textContent = '0';
                $('cancel-btn').disabled = true;
                return;
            }

            if (r.ok) {
                const d = await r.json();
                $('state').textContent    = d.state;
                $('progress').textContent = d.progress.toFixed(2);
                $('bar').value            = d.progress;
                $('done').textContent     = fmt(d.done);
                $('total').textContent    = fmt(d.total);
                $('down').textContent     = fmt(d.download_rate) + '/s';
                $('up').textContent       = fmt(d.upload_rate) + '/s';
                $('peers').textContent    = d.peers;
                $('seeds').textContent    = d.seeds;
            }
        } catch (e) { /* игнорируем сетевые ошибки */ }

        if (!stopped) setTimeout(poll, 1000);
    }

    $('cancel-btn').addEventListener('click', async () => {
        if (!confirm('Отменить загрузку и удалить скачанные файлы?')) return;

        const btn = $('cancel-btn');
        btn.disabled = true;
        btn.textContent = 'Отмена...';

        try {
            const r = await fetch('/cancel/' + id, { method: 'POST' });
            if (r.ok) {
                stopped = true;
                $('state').textContent    = 'Отменено';
                $('bar').value            = 0;
                $('progress').textContent = '0';
                $('down').textContent     = '0 B/s';
                $('up').textContent       = '0 B/s';
                btn.textContent = 'Отменено';
            } else {
                btn.disabled = false;
                btn.textContent = 'Отменить загрузку';
                alert('Не удалось отменить (торрент уже не существует?)');
            }
        } catch (e) {
            btn.disabled = false;
            btn.textContent = 'Отменить загрузку';
            alert('Ошибка сети: ' + e);
        }
    });

    poll();
})();