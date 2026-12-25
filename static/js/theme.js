(function () {
    'use strict';

    const root   = document.documentElement;
    const icon   = document.getElementById('theme-icon');
    const toggle = document.getElementById('theme-toggle');
    if (!toggle || !icon) return;

    function sync() {
        const dark = root.dataset.theme === 'dark';
        icon.textContent = dark ? '☀️' : '🌙';
        toggle.title = dark ? 'Светлая тема' : 'Тёмная тема';
        toggle.setAttribute('aria-label', toggle.title);
    }

    toggle.addEventListener('click', function () {
        const next = root.dataset.theme === 'dark' ? 'light' : 'dark';
        root.dataset.theme = next;
        try { localStorage.setItem('theme', next); } catch (e) { /* ignore */ }
        sync();
    });

    sync();
})();