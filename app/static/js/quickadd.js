/* Botón «+» junto a las listas desplegables de los formularios (ver app/core/quickadd.py).
 * - Lista de registros: abre el alta en una ventana; al cerrarla se actualizan las opciones y queda elegido lo nuevo.
 * - Lista de opciones de texto: deja escribir una opción personalizada que se guarda para todos.
 * - Listas que gobiernan la lógica (estado, prioridad, tipo…) no llevan «+».
 */
(function () {
    'use strict';
    var CFG = window.SAMI_QUICKADD;
    if (!CFG) return;
    var FIXED = {};
    (CFG.fixed || []).forEach(function (f) { FIXED[f] = true; });

    function csrf() {
        var m = document.querySelector('meta[name="csrf-token"]');
        var i = document.querySelector('input[name="csrf_token"]');
        return (m && m.content) || (i && i.value) || '';
    }

    function host() {
        try { if (window.self !== window.top && window.parent.SamiWindows) return window.parent.SamiWindows; } catch (e) { /* nada */ }
        return window.SamiWindows || null;
    }

    function kindOf(sel) {
        if (sel.dataset.noAdd !== undefined || sel.dataset.quickadd === 'off') return null;
        var form = sel.form;
        if (!form || (form.method || 'get').toLowerCase() !== 'post') return null;
        if (sel.dataset.quickaddUrl) return 'inline-url';
        var name = (sel.name || '').replace(/\[\]$/, '');
        if (!name) return null;
        if (CFG.entity[name]) return 'entity';
        if (sel.multiple || FIXED[name] || /_id$|_ids$/.test(name) || /^(is_|has_)/.test(name)) return null;
        return 'option';
    }

    function addCustomOptions(sel) {
        var extra = (CFG.custom || {})[sel.name];
        if (!extra || !extra.length) return;
        var have = {};
        Array.prototype.forEach.call(sel.options, function (o) { have[o.value] = true; });
        extra.forEach(function (v) {
            if (have[v]) return;
            var o = new Option(v, v);
            o.dataset.custom = '1';
            sel.add(o);
        });
    }

    function wrap(sel, button) {
        var parent = sel.parentElement;
        if (parent && parent.classList.contains('input-group')) { parent.appendChild(button); return; }
        var group = document.createElement('div');
        group.className = 'input-group qa-group' + (sel.classList.contains('form-select-sm') ? ' input-group-sm' : '');
        parent.insertBefore(group, sel);
        group.appendChild(sel);
        group.appendChild(button);
    }

    function pick(sel, value) {
        var found = Array.prototype.some.call(sel.options, function (o) { if (o.value === value) { o.selected = true; return true; } return false; });
        if (found) {
            sel.dispatchEvent(new Event('change', {bubbles: true}));
            if (window.jQuery && window.jQuery(sel).data('select2')) window.jQuery(sel).trigger('change');
        }
        return found;
    }

    /* Vuelve a pedir la pantalla y copia las opciones nuevas de la lista; elige la que apareció. */
    function refresh(sel, keep) {
        var before = {};
        Array.prototype.forEach.call(sel.options, function (o) { before[o.value] = true; });
        return fetch(window.location.href, {credentials: 'same-origin', headers: {'X-Requested-With': 'fetch'}})
            .then(function (r) { return r.text(); })
            .then(function (html) {
                var doc = new DOMParser().parseFromString(html, 'text/html');
                var fresh = doc.querySelector('select[name="' + CSS.escape(sel.name) + '"]');
                if (!fresh) return;
                var added = null;
                Array.prototype.forEach.call(fresh.options, function (o) {
                    if (before[o.value] || !o.value) return;
                    var opt = new Option(o.textContent, o.value);
                    sel.add(opt);
                    added = added || o.value;
                });
                if (added && !keep) pick(sel, added);
            })
            .catch(function () { /* sin red: se queda como estaba */ });
    }

    /* Enlaces «administrar» junto a una lista (data-refresh-select="id"): se abren en ventana y, al cerrarla o al
     * volver de otra pestaña, la lista se recarga con lo nuevo sin perder lo capturado en el formulario. */
    document.addEventListener('click', function (e) {
        var a = e.target.closest('a[data-refresh-select]');
        if (!a) return;
        var sel = document.getElementById(a.dataset.refreshSelect), h = host();
        if (!sel) return;
        e.preventDefault();
        if (h) h.open(a.href, a.title || 'Administrar', null, {onClose: function () { refresh(sel); }});
        else { window.open(a.href, '_blank'); }
    });
    window.addEventListener('focus', function () {
        document.querySelectorAll('a[data-refresh-select]').forEach(function (a) {
            var sel = document.getElementById(a.dataset.refreshSelect); if (sel) refresh(sel, true);
        });
    });

    function openEntity(sel) {
        var url = CFG.entity[sel.name];
        var h = host();
        var label = (sel.labels && sel.labels[0] ? sel.labels[0].textContent : sel.name).replace(/[*:]/g, '').trim();
        if (!h) { window.open(url, '_blank'); return; }
        h.open(url, 'Nuevo: ' + label, null, {onClose: function (dirty) { if (dirty) refresh(sel); }});
    }

    function inlineAdd(sel, kind, button) {
        var existing = sel.closest('.qa-group, .input-group').parentElement.querySelector('.qa-pop');
        if (existing) { existing.remove(); return; }
        var pop = document.createElement('div');
        pop.className = 'qa-pop shadow-sm';
        pop.innerHTML = '<div class="input-group input-group-sm"><input type="text" class="form-control" maxlength="200" ' +
            'placeholder="Escribe la nueva opción" aria-label="Nueva opción"><button type="button" class="btn btn-primary">Agregar</button>' +
            '<button type="button" class="btn btn-outline-secondary" aria-label="Cancelar">&times;</button></div>' +
            '<div class="qa-msg small text-danger mt-1" role="alert"></div>';
        var anchor = sel.closest('.qa-group, .input-group');
        anchor.insertAdjacentElement('afterend', pop);
        var input = pop.querySelector('input'), msg = pop.querySelector('.qa-msg');
        input.focus();
        function send() {
            var value = input.value.trim();
            if (!value) { input.focus(); return; }
            var body = new URLSearchParams();
            body.set('value', value);
            body.set('field', sel.name);
            body.set('csrf_token', csrf());
            fetch(kind === 'inline-url' ? sel.dataset.quickaddUrl : CFG.addUrl, {
                method: 'POST', credentials: 'same-origin', body: body,
                headers: {'X-CSRFToken': csrf(), 'X-Requested-With': 'fetch'}
            }).then(function (r) { return r.json().catch(function () { return {ok: false, error: 'No se pudo guardar.'}; }); })
              .then(function (res) {
                  if (!res.ok) { msg.textContent = res.error || 'No se pudo guardar.'; return; }
                  if (!pick(sel, res.value)) { sel.add(new Option(res.label || res.value, res.value)); pick(sel, res.value); }
                  CFG.custom[sel.name] = (CFG.custom[sel.name] || []).concat([res.value]);
                  pop.remove();
              }).catch(function () { msg.textContent = 'Sin conexión: intenta de nuevo.'; });
        }
        pop.querySelector('.btn-primary').addEventListener('click', send);
        pop.querySelector('.btn-outline-secondary').addEventListener('click', function () { pop.remove(); button.focus(); });
        input.addEventListener('keydown', function (e) {
            if (e.key === 'Enter') { e.preventDefault(); send(); }
            if (e.key === 'Escape') { e.preventDefault(); pop.remove(); button.focus(); }
        });
    }

    function enhance(sel) {
        if (sel.dataset.qaDone) return;
        sel.dataset.qaDone = '1';
        addCustomOptions(sel);
        var kind = kindOf(sel);
        if (!kind) return;
        var button = document.createElement('button');
        button.type = 'button';
        button.className = 'btn btn-outline-primary qa-btn';
        button.innerHTML = '<i class="fas fa-plus"></i>';
        var what = kind === 'entity' ? 'Dar de alta uno nuevo' : 'Agregar una opción personalizada';
        button.title = what;
        button.setAttribute('aria-label', what);
        button.addEventListener('click', function () {
            if (kind === 'entity') openEntity(sel); else inlineAdd(sel, kind, button);
        });
        wrap(sel, button);
    }

    function scan(root) {
        (root || document).querySelectorAll('main select, .sami-simple select').forEach(enhance);
    }

    document.addEventListener('DOMContentLoaded', function () { scan(); });
    window.SamiQuickAdd = {scan: scan, refresh: refresh};
})();
