/* Autoguardado de borradores: los formularios con data-autosave="clave" guardan lo capturado en este navegador
 * mientras se escribe. Si la página se cierra o se pierde la sesión, al volver se ofrece recuperarlo. Al guardar el
 * formulario el borrador se borra. No envía nada al servidor ni guarda contraseñas o archivos. */
(function () {
    'use strict';
    var SKIP = /csrf|password|token|phrase/i;
    function store() { try { return window.localStorage; } catch (e) { return null; } }
    function fields(form) {
        return Array.prototype.filter.call(form.elements, function (el) {
            return el.name && !SKIP.test(el.name) && !/^(file|submit|button|hidden|reset)$/.test(el.type);
        });
    }
    function snapshot(form) {
        var data = {};
        fields(form).forEach(function (el) {
            var v = el.type === 'checkbox' || el.type === 'radio' ? (el.checked ? el.value || 'on' : null) : el.value;
            if (v === null) return;
            (data[el.name] = data[el.name] || []).push(v);
        });
        return data;
    }
    function restore(form, data) {
        var seen = {};
        fields(form).forEach(function (el) {
            var list = data[el.name]; if (!list) return;
            var i = seen[el.name] || 0;
            if (el.type === 'checkbox' || el.type === 'radio') el.checked = list.indexOf(el.value || 'on') >= 0;
            else if (i < list.length) { el.value = list[i]; seen[el.name] = i + 1; }
            el.dispatchEvent(new Event('input', {bubbles: true}));
            el.dispatchEvent(new Event('change', {bubbles: true}));
        });
    }
    document.querySelectorAll('form[data-autosave]').forEach(function (form) {
        var ls = store(); if (!ls) return;
        var key = 'sami.draft.' + form.dataset.autosave, timer = null;
        var badge = document.createElement('div');
        badge.className = 'small text-muted autosave-state';
        badge.setAttribute('aria-live', 'polite');
        form.insertAdjacentElement('afterbegin', badge);
        var initial = JSON.stringify(snapshot(form));
        var saved = null;
        try { saved = JSON.parse(ls.getItem(key) || 'null'); } catch (e) { saved = null; }
        if (saved && saved.data && JSON.stringify(saved.data) !== initial) {
            var when = new Date(saved.at);
            var bar = document.createElement('div');
            bar.className = 'alert alert-info d-flex flex-wrap align-items-center gap-2 py-2';
            bar.innerHTML = '<i class="fas fa-clock-rotate-left"></i><span class="me-auto">Hay un borrador sin guardar del ' + when.toLocaleString('es-MX') +
                '.</span><button type="button" class="btn btn-sm btn-primary">Recuperar</button><button type="button" class="btn btn-sm btn-outline-secondary">Descartar</button>';
            form.insertAdjacentElement('afterbegin', bar);
            bar.querySelector('.btn-primary').addEventListener('click', function () { restore(form, saved.data); bar.remove(); badge.textContent = 'Borrador recuperado: revisa y guarda.'; });
            bar.querySelector('.btn-outline-secondary').addEventListener('click', function () { ls.removeItem(key); bar.remove(); });
        }
        function save() {
            var data = snapshot(form);
            if (JSON.stringify(data) === initial) return;
            try { ls.setItem(key, JSON.stringify({at: Date.now(), data: data})); } catch (e) { return; }
            badge.innerHTML = '<i class="fas fa-check me-1"></i>Borrador guardado en este equipo ' + new Date().toLocaleTimeString('es-MX', {hour: '2-digit', minute: '2-digit'}) + ' (se envía al presionar Guardar)';
        }
        form.addEventListener('input', function () { clearTimeout(timer); timer = setTimeout(save, 800); });
        form.addEventListener('change', function () { clearTimeout(timer); timer = setTimeout(save, 300); });
        form.addEventListener('submit', function () { try { ls.removeItem(key); } catch (e) { /* nada */ } });
    });
})();
