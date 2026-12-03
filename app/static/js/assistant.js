/* Burbuja del asistente de SAMI (app/services/assistant.py): siempre encima, se arrastra a donde quieras, se
 * minimiza o se oculta. La posición, si está oculta y la conversación se recuerdan en este navegador. */
(function () {
    'use strict';
    var CFG = window.SAMI_ASSISTANT;
    if (!CFG || window.self !== window.top) return;              // nunca dentro de las ventanas emergentes
    var KEY = 'sami.assistant.', store = {
        get: function (k, d) { try { var v = localStorage.getItem(KEY + k); return v === null ? d : JSON.parse(v); } catch (e) { return d; } },
        set: function (k, v) { try { localStorage.setItem(KEY + k, JSON.stringify(v)); } catch (e) { /* nada */ } }
    };
    var history = [];
    try { history = JSON.parse(sessionStorage.getItem(KEY + 'history') || '[]'); } catch (e) { history = []; }

    /* Logo de SAMI («S» con su red neuronal) */
    var MARK = '<svg class="sa-mark" aria-hidden="true" viewBox="0 0 64 64"><rect width="64" height="64" rx="14" fill="#0B1220"/>' +
        '<path d="M39.66 15.57A10 10 0 1 0 32 32A10 10 0 1 1 24.34 48.43" fill="none" stroke="#fff" stroke-width="7.5" stroke-linecap="round"/>' +
        '<path d="M39.66 15.57L32 32L24.34 48.43" fill="none" stroke="#94A3B8" stroke-width="1.8"/>' +
        '<circle cx="39.66" cy="15.57" r="3.7" fill="#2563EB"/><circle cx="24.34" cy="48.43" r="3.7" fill="#2563EB"/><circle cx="32" cy="32" r="4.4" fill="#F59E0B"/></svg>';
    var root = document.createElement('div');
    root.className = 'sa-root';
    root.innerHTML =
        '<button type="button" class="sa-bubble" aria-label="Abrir el asistente de SAMI" title="Asistente de SAMI (arrástrame)">' +
        MARK + '</button>' +
        '<section class="sa-panel" role="dialog" aria-label="Asistente de SAMI" hidden>' +
        '  <header class="sa-head">' + MARK + '<div class="sa-title"><strong>Asistente</strong><small></small></div>' +
        '    <button type="button" class="sa-btn sa-clear" title="Nueva conversación" aria-label="Nueva conversación"><i class="fas fa-rotate-left"></i></button>' +
        '    <button type="button" class="sa-btn sa-min" title="Minimizar" aria-label="Minimizar"><i class="fas fa-minus"></i></button>' +
        '    <button type="button" class="sa-btn sa-off" title="Ocultar la burbuja (vuelve desde tu menú de usuario)" aria-label="Ocultar el asistente"><i class="fas fa-eye-slash"></i></button>' +
        '  </header>' +
        '  <div class="sa-log" aria-live="polite"></div>' +
        '  <div class="sa-chips"></div>' +
        '  <form class="sa-form"><label class="visually-hidden" for="saInput">Tu pregunta</label>' +
        '    <textarea id="saInput" rows="1" maxlength="1500" placeholder="Pregunta lo que necesites…"></textarea>' +
        '    <button type="submit" class="sa-send" aria-label="Enviar"><i class="fas fa-paper-plane"></i></button></form>' +
        '</section>';
    document.body.appendChild(root);
    var bubble = root.querySelector('.sa-bubble'), panel = root.querySelector('.sa-panel'), log = root.querySelector('.sa-log');
    var input = root.querySelector('textarea'), form = root.querySelector('.sa-form');
    root.querySelector('.sa-title small').textContent = CFG.label || '';

    /* ---------- Mostrar / ocultar ---------- */
    function applyHidden() { root.hidden = !!store.get('off', false); syncMenu(); }
    function syncMenu() {
        var item = document.getElementById('samiAssistantToggle');
        if (item) item.querySelector('span').textContent = store.get('off', false) ? 'Mostrar el asistente' : 'Ocultar el asistente';
    }
    // En fase de captura: el menú de usuario detiene la propagación de sus clics y el aviso nunca llegaba
    document.addEventListener('click', function (e) {
        var t = e.target.closest('#samiAssistantToggle');
        if (!t) return;
        e.preventDefault();
        e.stopPropagation();
        store.set('off', !store.get('off', false));
        applyHidden();
        if (!store.get('off', false)) { bubble.classList.add('sa-pulse'); setTimeout(function () { bubble.classList.remove('sa-pulse'); }, 1200); }
    }, true);
    root.querySelector('.sa-off').addEventListener('click', function () { store.set('off', true); applyHidden(); });
    root.querySelector('.sa-min').addEventListener('click', function () { toggle(false); });
    root.querySelector('.sa-clear').addEventListener('click', function () {
        history = [];
        save();
        log.innerHTML = '';
        greet();
    });

    /* ---------- Arrastrar ---------- */
    function clamp(x, y) {
        var w = bubble.offsetWidth || 56, h = bubble.offsetHeight || 56;
        return [Math.max(6, Math.min(window.innerWidth - w - 6, x)), Math.max(6, Math.min(window.innerHeight - h - 6, y))];
    }
    function place(x, y) {
        var p = clamp(x, y);
        root.style.left = p[0] + 'px';
        root.style.top = p[1] + 'px';
        root.style.right = root.style.bottom = 'auto';
        root.classList.toggle('sa-left', p[0] < window.innerWidth / 2);
        root.classList.toggle('sa-top', p[1] < window.innerHeight / 2);
    }
    var pos = store.get('pos', null);
    /* Sin posición guardada (o ventana aún sin medidas) queda abajo a la derecha por CSS */
    if (pos && window.innerWidth > 200) place(pos[0] * window.innerWidth, pos[1] * window.innerHeight);
    var drag = null;
    bubble.addEventListener('pointerdown', function (e) {
        var r = root.getBoundingClientRect();
        drag = {x: e.clientX, y: e.clientY, left: r.left, top: r.top, moved: false};
        bubble.setPointerCapture(e.pointerId);
    });
    bubble.addEventListener('pointermove', function (e) {
        if (!drag) return;
        var dx = e.clientX - drag.x, dy = e.clientY - drag.y;
        if (Math.abs(dx) + Math.abs(dy) > 5) drag.moved = true;
        if (drag.moved) place(drag.left + dx, drag.top + dy);
    });
    bubble.addEventListener('pointerup', function () {
        if (!drag) return;
        var moved = drag.moved;
        drag = null;
        if (moved) store.set('pos', [root.offsetLeft / window.innerWidth, root.offsetTop / window.innerHeight]);
        else toggle();
    });
    bubble.addEventListener('keydown', function (e) {           // también se mueve con el teclado
        var step = e.shiftKey ? 40 : 12, m = {ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step]}[e.key];
        if (!m) return;
        e.preventDefault();
        place(root.offsetLeft + m[0], root.offsetTop + m[1]);
        store.set('pos', [root.offsetLeft / window.innerWidth, root.offsetTop / window.innerHeight]);
    });
    window.addEventListener('resize', function () {
        var saved = store.get('pos', null);
        if (saved) place(saved[0] * window.innerWidth, saved[1] * window.innerHeight);
    });

    function toggle(open) {
        var show = open === undefined ? panel.hidden : open;
        panel.hidden = !show;
        root.classList.toggle('sa-open', show);
        store.set('open', show);
        if (show) { if (!log.children.length) greet(); setTimeout(function () { input.focus(); }, 30); log.scrollTop = log.scrollHeight; }
    }

    /* ---------- Conversación ---------- */
    function esc(s) { return String(s).replace(/[&<>"']/g, function (c) { return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]; }); }
    function format(text) {
        var html = esc(text)
            .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
            .replace(/\[([^\]]+)\]\((\/[^)\s]*)\)/g, '<a href="$2">$1</a>')     // sólo enlaces internos
            .replace(/`([^`]+)`/g, '<code>$1</code>');
        return html.replace(/\n/g, '<br>');
    }
    function add(role, text, extra) {
        var div = document.createElement('div');
        div.className = 'sa-msg sa-' + role;
        div.innerHTML = format(text);
        if (extra && extra.links && extra.links.length) {
            var links = document.createElement('div');
            links.className = 'sa-links';
            extra.links.slice(0, 5).forEach(function (l) {
                if (!l.url || l.url.charAt(0) !== '/') return;
                var a = document.createElement('a');
                a.href = l.url;
                a.textContent = l.label;
                links.appendChild(a);
            });
            div.appendChild(links);
        }
        if (extra && extra.note) {
            var n = document.createElement('div');
            n.className = 'sa-note';
            n.textContent = extra.note;
            div.appendChild(n);
        }
        log.appendChild(div);
        log.scrollTop = log.scrollHeight;
        return div;
    }
    function save() { try { sessionStorage.setItem(KEY + 'history', JSON.stringify(history.slice(-20))); } catch (e) { /* nada */ } }
    function greet() {
        if (history.length) { history.forEach(function (h) { add(h.role === 'user' ? 'user' : 'bot', h.content); }); return; }
        add('bot', 'Hola, soy el asistente de SAMI. Pregúntame por órdenes, avisos, preventivos, existencias o cómo hacer algo en el sistema.');
    }
    var chips = root.querySelector('.sa-chips');
    (CFG.suggestions || []).forEach(function (s) {
        var b = document.createElement('button');
        b.type = 'button';
        b.textContent = s;
        b.addEventListener('click', function () { send(s); });
        chips.appendChild(b);
    });

    var busy = false;
    function send(text) {
        text = (text || '').trim();
        if (!text || busy) return;
        busy = true;
        add('user', text);
        input.value = '';
        var wait = add('bot', '…');
        wait.classList.add('sa-wait');
        fetch(CFG.url, {method: 'POST', credentials: 'same-origin',
                        headers: {'Content-Type': 'application/json', 'X-Requested-With': 'fetch'},
                        body: JSON.stringify({q: text, history: history.slice(-10), page: document.title})})
            .then(function (r) { return r.json().catch(function () { return {ok: false, error: 'Respuesta inesperada.'}; }); })
            .then(function (res) {
                wait.remove();
                if (!res.ok) { add('bot', res.error || 'No pude contestar.'); return; }
                add('bot', res.answer, res);
                history.push({role: 'user', content: text}, {role: 'assistant', content: res.answer});
                save();
            })
            .catch(function () { wait.remove(); add('bot', 'Sin conexión con SAMI.'); })
            .then(function () { busy = false; });
    }
    form.addEventListener('submit', function (e) { e.preventDefault(); send(input.value); });
    input.addEventListener('keydown', function (e) {
        if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(input.value); }
        if (e.key === 'Escape') toggle(false);
    });
    input.addEventListener('input', function () { input.style.height = 'auto'; input.style.height = Math.min(120, input.scrollHeight) + 'px'; });

    applyHidden();
    if (store.get('open', false)) toggle(true);
})();
