(function () {
    'use strict';

    const container = document.getElementById('torrents');
    const emptyEl = document.getElementById('empty');
    const queueInfoEl = document.getElementById('queue-info');

    const overallEl = document.getElementById('overall');
    const overallProgressEl = document.getElementById('overall-progress');
    const overallBarEl = document.getElementById('overall-bar');
    const overallDoneEl = document.getElementById('overall-done');
    const overallTotalEl = document.getElementById('overall-total');

    if (!container) return;

    const cards = new Map();
    const data = new Map();
    const pending = new Set();

    let busy = false;
    let timer = null;

    function fmt(b) {
        if (typeof b !== 'number' || !isFinite(b) || b < 0) b = 0;
        const units = ['B', 'KB', 'MB', 'GB', 'TB'];
        let i = 0;
        while (b >= 1024 && i < units.length - 1) { b /= 1024; i++; }
        return b.toFixed(1) + ' ' + units[i];
    }

    function setText(el, text) {
        if (el) el.textContent = text;
    }

    function createCard(tid) {
        const card = document.createElement('div');
        card.className = 'card torrent-card';
        card.dataset.id = tid;

        card.innerHTML = `
            <h2 class="torrent-name"></h2>
            <div class="progress-head">
                <span class="label">Прогресс</span>
                <span class="value"><span class="progress">0</span>%</span>
            </div>
            <progress class="bar" value="0" max="100"></progress>
            <div class="stats">
                <div class="row">
                    <span class="label">Состояние</span>
                    <span class="value state">—</span>
                </div>
                <div class="row">
                    <span class="label">Скачано</span>
                    <span class="value"><span class="done">0</span> / <span class="total">0</span></span>
                </div>
                <div class="row">
                    <span class="label">↓ / ↑</span>
                    <span class="value"><span class="down">0</span> / <span class="up">0</span></span>
                </div>
                <div class="row">
                    <span class="label">Пиры / сиды</span>
                    <span class="value"><span class="peers">0</span> / <span class="seeds">0</span></span>
                </div>
                <div class="row error-row" hidden>
                    <span class="label">Ошибка</span>
                    <span class="value error"></span>
                </div>
            </div>
            <div class="actions torrent-actions">
                <button type="button" class="pause-btn">Пауза</button>
                <button type="button" class="cancel-btn">Отменить загрузку</button>
            </div>
        `;

        const refs = {
            name: card.querySelector('.torrent-name'),
            progress: card.querySelector('.progress'),
            bar: card.querySelector('.bar'),
            state: card.querySelector('.state'),
            done: card.querySelector('.done'),
            total: card.querySelector('.total'),
            down: card.querySelector('.down'),
            up: card.querySelector('.up'),
            peers: card.querySelector('.peers'),
            seeds: card.querySelector('.seeds'),
            errorRow: card.querySelector('.error-row'),
            error: card.querySelector('.error'),
            pauseBtn: card.querySelector('.pause-btn'),
            cancelBtn: card.querySelector('.cancel-btn'),
        };

        container.appendChild(card);
        cards.set(tid, { el: card, refs });
        return { el: card, refs };
    }

    function updateCard(tid, d) {
        let entry = cards.get(tid);
        if (!entry) entry = createCard(tid);
        const { refs } = entry;

        setText(refs.name, d.name || 'Без названия');
        setText(refs.state, d.state || '—');
        setText(refs.progress, (Number(d.progress) || 0).toFixed(2));
        refs.bar.value = Number(d.progress) || 0;
        setText(refs.done, fmt(d.done));
        setText(refs.total, fmt(d.total));
        setText(refs.down, fmt(d.download_rate) + '/s');
        setText(refs.up, fmt(d.upload_rate) + '/s');
        setText(refs.peers, d.peers != null ? d.peers : 0);
        setText(refs.seeds, d.seeds != null ? d.seeds : 0);

        const errText = (typeof d.error === 'string' && d.error.trim() && !d.error.includes('object at 0x'))
            ? d.error.trim()
            : '';

        if (errText) {
            refs.errorRow.hidden = false;
            setText(refs.error, errText);
        } else {
            refs.errorRow.hidden = true;
            setText(refs.error, '');
        }

        refs.pauseBtn.textContent = d.paused ? 'Продолжить' : 'Пауза';

        const isPending = pending.has(tid);
        refs.pauseBtn.disabled = isPending;
        refs.cancelBtn.disabled = isPending;
    }

    function removeCard(tid) {
        const entry = cards.get(tid);
        if (!entry) return;
        entry.el.remove();
        cards.delete(tid);
    }

    function render(list) {
        const seen = new Set();

        for (const d of list) {
            const tid = d.tid;
            if (!tid) continue;
            seen.add(tid);
            data.set(tid, d);
            updateCard(tid, d);
        }

        for (const tid of Array.from(cards.keys())) {
            if (!seen.has(tid)) {
                removeCard(tid);
                data.delete(tid);
            }
        }

        if (emptyEl) emptyEl.hidden = list.length > 0;
    }

    function renderOverall(overall, totalCount) {
        if (!overallEl) return;

        if (!overall || !totalCount) {
            overallEl.hidden = true;
            return;
        }

        overallEl.hidden = false;

        const progress = Math.max(0, Math.min(100, Number(overall.progress) || 0));

        setText(overallProgressEl, progress.toFixed(2));
        if (overallBarEl) overallBarEl.value = progress;
        setText(overallDoneEl, fmt(overall.done));
        setText(overallTotalEl, fmt(overall.total));
    }

    function renderQueueInfo(limits, counts, total) {
        if (!queueInfoEl) return;
        if (!limits || !counts) {
            queueInfoEl.hidden = true;
            return;
        }

        const parts = [];
        if (limits.active_limit) {
            parts.push('Активно: ' + counts.active + ' / ' + limits.active_limit);
        }
        if (limits.max_queued != null) {
            parts.push('В очереди: ' + counts.queued + ' / ' + limits.max_queued);
        }
        if (limits.max_total) {
            parts.push('Всего: ' + total + ' / ' + limits.max_total);
        }
        if (counts.paused) {
            parts.push('На паузе: ' + counts.paused);
        }

        queueInfoEl.textContent = parts.join(' · ');
        queueInfoEl.hidden = parts.length === 0;
    }

    async function refresh() {
        if (busy) return;
        busy = true;
        try {
            const r = await fetch('/torrents');
            if (r.ok) {
                const payload = await r.json();
                const isArray = Array.isArray(payload);
                const list = isArray ? payload : (payload.torrents || []);

                render(list);

                if (!isArray) {
                    renderOverall(payload.overall, list.length);
                    renderQueueInfo(payload.limits, payload.counts, list.length);
                } else {
                    renderOverall(null, list.length);
                    if (queueInfoEl) queueInfoEl.hidden = true;
                }
            }
        } catch (e) {
            /* сетевые ошибки игнорируем */
        }
        busy = false;
    }

    function schedule() {
        clearTimeout(timer);
        timer = setTimeout(async () => {
            await refresh();
            schedule();
        }, 1000);
    }

    container.addEventListener('click', async (e) => {
        const btn = e.target.closest('button');
        if (!btn) return;

        const card = btn.closest('.torrent-card');
        if (!card) return;

        const tid = card.dataset.id;
        if (!tid) return;

        if (btn.classList.contains('pause-btn')) {
            const current = data.get(tid) || {};
            const endpoint = current.paused ? '/resume/' : '/pause/';

            pending.add(tid);
            btn.disabled = true;

            try {
                const r = await fetch(endpoint + encodeURIComponent(tid), {
                    method: 'POST'
                });
                if (!r.ok) {
                    alert('Не удалось изменить состояние торрента');
                }
            } catch (err) {
                alert('Ошибка сети: ' + err);
            }

            pending.delete(tid);
            await refresh();
            schedule();
        } else if (btn.classList.contains('cancel-btn')) {
            if (!confirm('Отменить загрузку и удалить скачанные файлы?')) return;

            pending.add(tid);
            btn.disabled = true;
            btn.textContent = 'Отмена...';

            try {
                const r = await fetch('/cancel/' + encodeURIComponent(tid), {
                    method: 'POST'
                });
                if (!r.ok) {
                    btn.disabled = false;
                    btn.textContent = 'Отменить загрузку';
                    alert('Не удалось отменить (торрент уже не существует?)');
                }
            } catch (err) {
                btn.disabled = false;
                btn.textContent = 'Отменить загрузку';
                alert('Ошибка сети: ' + err);
            }

            pending.delete(tid);
            await refresh();
            schedule();
        }
    });

    const uploadForm = document.querySelector('form.upload');
    if (uploadForm) {
        uploadForm.addEventListener('submit', async (e) => {
            e.preventDefault();

            const btn = uploadForm.querySelector('button[type=submit]');
            if (btn) {
                btn.disabled = true;
                btn.textContent = 'Загрузка...';
            }

            try {
                const fd = new FormData(uploadForm);
                const r = await fetch(uploadForm.action, {
                    method: 'POST',
                    body: fd
                });

                if (r.ok) {
                    window.location.reload();
                    return;
                }

                const text = (await r.text()).trim();
                alert(text || ('Ошибка загрузки (' + r.status + ')'));
            } catch (err) {
                alert('Ошибка сети: ' + err);
            } finally {
                if (btn) {
                    btn.disabled = false;
                    btn.textContent = 'Загрузить';
                }
            }
        });
    }

    document.addEventListener('visibilitychange', () => {
        if (!document.hidden) {
            refresh();
            schedule();
        }
    });

    window.addEventListener('focus', () => {
        refresh();
        schedule();
    });

    refresh();
    schedule();
})();   