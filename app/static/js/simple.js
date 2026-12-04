/* Modo sencillo (app/blueprints/sencillo): secciones a pantalla completa, pasos que aparecen conforme se llenan,
 * obligatorios marcados al vuelo, autoguardado del alta de equipo y envío en línea del resto de los flujos. */
(function () {
    'use strict';
    var root = document.getElementById('samiSimple');
    if (!root) return;
    var sections = Array.prototype.slice.call(root.querySelectorAll('.ss-sec'));

    /* ---------- Navegación ---------- */
    /* Desplazamiento suave; si el navegador no lo anima (ventana en segundo plano, ahorro de energía), salta directo. */
    function jump(el) {
        if (!el) return;
        var before = window.scrollY;
        el.scrollIntoView({behavior: 'smooth', block: 'start'});
        setTimeout(function () {
            if (Math.abs(window.scrollY - before) < 2 && Math.abs(el.getBoundingClientRect().top) > 80) {
                el.scrollIntoView({behavior: 'instant', block: 'start'});
            }
        }, 450);
    }
    function visible() { return sections.filter(function (s) { return !s.classList.contains('ss-locked'); }); }
    function current() {
        var list = visible(), mid = window.innerHeight / 3, best = list[0];
        list.forEach(function (s) { if (s.getBoundingClientRect().top <= mid) best = s; });
        return best;
    }
    function go(delta) {
        var list = visible(), i = list.indexOf(current());
        jump(list[Math.max(0, Math.min(list.length - 1, i + delta))]);
    }
    document.addEventListener('keydown', function (e) {
        var t = e.target, typing = t && (/^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName) || t.isContentEditable);
        if (typing || e.altKey || e.ctrlKey || e.metaKey || document.documentElement.classList.contains('sw-lock')) return;
        if (e.key === 'ArrowDown' || e.key === 'PageDown') { e.preventDefault(); go(1); }
        if (e.key === 'ArrowUp' || e.key === 'PageUp') { e.preventDefault(); go(-1); }
        if (e.key === 'Home') { e.preventDefault(); jump(sections[0]); }
    });
    root.addEventListener('click', function (e) {
        var a = e.target.closest('a[href^="#ss-"]');
        if (!a) return;
        e.preventDefault();
        var target = document.querySelector(a.getAttribute('href'));
        jump(target);
        var first = target && target.querySelector('input:not([type=hidden]):not([type=search]), textarea, select');
        if (first) setTimeout(function () { try { first.focus({preventScroll: true}); } catch (x) { /* nada */ } }, 500);
    });
    var dots = Array.prototype.slice.call(root.querySelectorAll('.ss-dots a'));
    function markDot() {
        var cur = current();
        dots.forEach(function (d) { d.classList.toggle('active', !!cur && d.getAttribute('href') === '#' + cur.id); });
    }
    window.addEventListener('scroll', function () { window.requestAnimationFrame(markDot); }, {passive: true});
    markDot();

    /* ---------- Pasos progresivos y obligatorios ---------- */
    function filled(el) {
        if (el.type === 'radio') return !!el.form.querySelector('input[name="' + el.name + '"]:checked');
        if (el.type === 'checkbox') return el.checked;
        return !!(el.value || '').trim();
    }
    function requiredOf(scope) {
        return Array.prototype.slice.call(scope.querySelectorAll('[required]')).filter(function (el) { return !el.closest('[hidden]'); });
    }
    function badge(label, ok) {
        label.classList.toggle('ok', !!ok);
        label.textContent = ok ? 'listo ✓' : 'obligatorio';
    }
    function refreshSteps(form) {
        var open = true;
        form.querySelectorAll(':scope > .ss-step').forEach(function (step) {
            step.classList.toggle('ss-hidden', !open);
            requiredOf(step).forEach(function (el) { if (!filled(el)) open = false; });
        });
        form.querySelectorAll('.ss-req').forEach(function (label) {
            var host = label.parentElement, forId = host.getAttribute('for');
            var el = forId ? document.getElementById(forId) : host.parentElement.querySelector('[required]');
            if (el) badge(label, filled(el));
        });
        return requiredOf(form).every(filled);
    }

    function status(form, text, kind) {
        var box = form.closest('.ss-card') || form, s = form.querySelector('.ss-status') || box.querySelector('.ss-status');
        if (!s) return;
        s.textContent = text || '';
        s.className = 'ss-status' + (kind ? ' text-' + kind : '');
    }
    function post(url, data) {
        return fetch(url, {method: 'POST', body: data, credentials: 'same-origin', headers: {'X-Requested-With': 'fetch'}})
            .then(function (r) {
                return r.json().catch(function () {
                    return {ok: false, error: r.status === 403 ? 'No tienes permiso para esto.' : 'Respuesta inesperada del servidor.'};
                });
            })
            .catch(function () { return {ok: false, error: 'Sin conexión: intenta de nuevo.'}; });
    }
    function done(form, res) {
        var s = form.querySelector('.ss-status') || (form.closest('.ss-card') || form).querySelector('.ss-status');
        if (!s) return;
        s.textContent = '✓ ' + res.message + ' ';
        if (res.url) {
            var a = document.createElement('a');
            a.href = res.url;
            a.textContent = 'Ver';
            s.appendChild(a);
        }
        s.className = 'ss-status text-success';
    }

    /* «Es nueva» / «nuevo»: despliega su sección y vuelve obligatorios sus campos */
    function wireSubs(form) {
        form.querySelectorAll('select').forEach(function (sel) {
            var sub = sel.parentElement.querySelector('.ss-sub[data-when]');
            if (!sub) return;
            sel.addEventListener('change', function () {
                var on = sel.value === sub.dataset.when;
                sub.hidden = !on;
                sub.querySelectorAll('[data-sub-required]').forEach(function (el) { el.required = on; });
                refreshSteps(form);
            });
        });
    }

    /* ---------- Envío en línea de los flujos (.ss-action) ---------- */
    root.querySelectorAll('form.ss-action').forEach(function (form) {
        refreshSteps(form);
        wireSubs(form);
        form.addEventListener('input', function () { refreshSteps(form); });
        form.addEventListener('change', function () { refreshSteps(form); });
        form.addEventListener('submit', function (e) {
            e.preventDefault();
            var data = new FormData(form), btn = e.submitter;
            if (btn && btn.name) data.set(btn.name, btn.value);
            /* Autónomo: «Anomalía» primero pide la descripción */
            if (btn && btn.classList.contains('ss-anomaly-btn')) {
                var box = form.querySelector('.ss-anomaly');
                if (box.hidden) {
                    box.hidden = false;
                    box.querySelector('input').focus();
                    status(form, 'Describe lo que encontraste y vuelve a presionar «Anomalía».', 'warning');
                    return;
                }
                if (!box.querySelector('input').value.trim()) { status(form, 'Falta describir la anomalía.', 'danger'); return; }
            }
            var missing = requiredOf(form).filter(function (el) { return !filled(el); });
            if (missing.length) { status(form, 'Falta lo obligatorio.', 'danger'); missing[0].focus(); return; }
            var buttons = form.querySelectorAll('button');
            buttons.forEach(function (b) { b.disabled = true; });
            status(form, 'Guardando…', 'muted');
            post(form.dataset.url, data).then(function (res) {
                buttons.forEach(function (b) { b.disabled = false; });
                if (!res.ok) { status(form, res.error, 'danger'); return; }
                var card = form.closest('.ss-card');
                var row = res.remove ? (form.closest('.ss-incident') || (form.classList.contains('ss-rowform') ? form : form.closest('.ss-row'))) : null;
                if (row && card) { done(card, res); vanish(row); }
                else done(form, res);
                if (form.hasAttribute('data-reset')) {
                    form.reset();
                    form.querySelectorAll('.ss-sub[data-when]').forEach(function (s) { s.hidden = true; });
                    refreshSteps(form);
                }
                if (form.hasAttribute('data-reload')) setTimeout(function () { window.location.reload(); }, 1200);
            });
        });
    });

    function vanish(row) {
        var list = row.parentElement;
        row.classList.add('ss-gone');
        setTimeout(function () {
            row.remove();
            if (list && list.classList.contains('vstack') && !list.children.length) {
                list.outerHTML = '<div class="ss-empty"><i class="fas fa-circle-check"></i>Todo atendido.</div>';
            }
        }, 400);
    }

    /* Descartar / cerrar un aviso sin OT */
    root.addEventListener('click', function (e) {
        var b = e.target.closest('.ss-discard');
        if (!b) return;
        var reason = window.prompt('¿Por qué se descarta o se cierra sin OT? (duplicado, ya se resolvió, no procede…)');
        if (reason === null) return;
        var card = b.closest('.ss-card');
        if (!reason.trim()) { status(card, 'Escribe el motivo para descartar.', 'danger'); return; }
        var data = new FormData();
        data.set('notes', reason.trim());
        data.set('how', /resolv|arregl|ajust|listo/i.test(reason) ? 'closed' : 'discarded');
        post(b.dataset.url, data).then(function (res) {
            if (!res.ok) { status(card, res.error, 'danger'); return; }
            done(card, res);
            var row = b.closest('.ss-incident');
            if (row) vanish(row);
        });
    });

    /* ---------- Consulta rápida de equipos ---------- */
    var lookup = document.getElementById('ssLookup'), result = document.getElementById('ssLookupResult'), lt;
    function search(q) {
        if (!lookup) return;
        clearTimeout(lt);
        lt = setTimeout(function () {
            if (q.trim().length < 2) { result.innerHTML = ''; return; }
            fetch(lookup.dataset.url + '?q=' + encodeURIComponent(q), {credentials: 'same-origin'})
                .then(function (r) { return r.json(); })
                .then(function (res) { result.innerHTML = res.html || ''; })
                .catch(function () { result.textContent = 'Sin conexión.'; });
        }, 300);
    }
    if (lookup) lookup.addEventListener('input', function () { search(lookup.value); });
    var quick = document.getElementById('ssQuickSearch');
    if (quick && lookup) {
        quick.addEventListener('keydown', function (e) {
            if (e.key !== 'Enter') return;
            e.preventDefault();
            lookup.value = quick.value;
            search(quick.value);
            jump(document.getElementById('ss-consulta'));
        });
    }
    root.addEventListener('click', function (e) {
        var b = e.target.closest('.ss-goto');
        if (!b) return;
        var target = document.querySelector(b.dataset.target), field = document.querySelector(b.dataset.field);
        if (!target) return;
        if (field) { field.value = b.dataset.value; field.dispatchEvent(new Event('change', {bubbles: true})); }
        jump(target);
    });

    /* ---------- Alta de equipo: autoguardado y secciones que se abren después ---------- */
    var equipmentId = null, timers = {};
    function unlock() {
        root.querySelectorAll('.ss-locked[data-after="ssEquipo"]').forEach(function (s) { s.classList.remove('ss-locked'); });
        root.querySelectorAll('#ssEquipo input[name="id"], #ssUbicacion input[name="id"]').forEach(function (i) { i.value = equipmentId; });
    }
    function autosave(form) {
        var fid = form.getAttribute('id');         // la propiedad id la tapa el campo oculto name="id"
        clearTimeout(timers[fid]);
        timers[fid] = setTimeout(function () {
            if (!refreshSteps(form)) { status(form, 'Completa lo obligatorio para guardar.', 'muted'); return; }
            if (fid !== 'ssEquipo' && !equipmentId) return;
            status(form, 'Guardando…', 'muted');
            post(form.dataset.url, new FormData(form)).then(function (res) {
                if (!res.ok) { status(form, res.error, 'danger'); return; }
                var first = !equipmentId;
                equipmentId = res.id;
                if (res.code && fid === 'ssEquipo') {
                    form.querySelector('[name="code"]').value = res.code;
                    if (window.SAMICodeField) window.SAMICodeField.saved(form, res.code, res.id);
                }
                status(form, '✓ ' + res.message, 'success');
                var ver = document.getElementById('ssVerEquipo');
                if (ver && res.url) { ver.href = res.url; ver.hidden = false; }
                if (first) {
                    unlock();
                    setTimeout(function () { jump(document.getElementById('ss-ubicacion')); }, 600);
                }
            });
        }, 700);
    }
    root.querySelectorAll('form.ss-auto').forEach(function (form) {
        refreshSteps(form);
        form.addEventListener('input', function () { refreshSteps(form); autosave(form); });
        form.addEventListener('change', function () { refreshSteps(form); autosave(form); });
        form.addEventListener('submit', function (e) { e.preventDefault(); autosave(form); });
    });

    function sublist(form, selectName, newValue, subId, listId) {
        if (!form) return;
        var sel = form.querySelector('[name="' + selectName + '"]'), sub = document.getElementById(subId);
        function toggle() {
            var on = sel.value === newValue;
            sub.hidden = !on;
            sub.querySelectorAll('[data-sub-required]').forEach(function (el) { el.required = on; });
            refreshSteps(form);
            if (on) setTimeout(function () { sub.querySelector('input').focus(); }, 50);
        }
        sel.addEventListener('change', toggle);
        form.addEventListener('input', function () { refreshSteps(form); });
        form.addEventListener('submit', function (e) {
            e.preventDefault();
            if (!equipmentId) { status(form, 'Primero guarda el equipo arriba.', 'danger'); return; }
            if (!sel.value) { status(form, 'Elige una opción.', 'danger'); sel.focus(); return; }
            var missing = requiredOf(form).filter(function (el) { return !filled(el); });
            if (missing.length) { status(form, 'Falta lo obligatorio de la sección nueva.', 'danger'); missing[0].focus(); return; }
            status(form, 'Guardando…', 'muted');
            post(form.dataset.urlTpl.replace('/0/', '/' + equipmentId + '/'), new FormData(form)).then(function (res) {
                if (!res.ok) { status(form, res.error, 'danger'); return; }
                var li = document.createElement('li');
                li.innerHTML = '<i class="fas fa-check text-success me-2"></i>';
                li.appendChild(document.createTextNode(res.label + (res.quantity ? ' × ' + res.quantity + ' ' + (res.unit || '') : '')));
                document.getElementById(listId).appendChild(li);
                if (sel.value === newValue && res.part_id) sel.add(new Option(res.label, res.part_id));
                sub.querySelectorAll('input').forEach(function (i) { i.value = ''; });
                sel.value = '';
                toggle();
                status(form, '✓ ' + res.message, 'success');
            });
        });
    }
    sublist(document.getElementById('ssRefaccion'), 'spare_part_id', 'nueva', 'ssNuevaRef', 'ssRefList');
    sublist(document.getElementById('ssComponente'), 'component_id', 'nuevo', 'ssNuevoComp', 'ssCompList');

    var plans = document.getElementById('ssPlanes');
    if (plans) plans.addEventListener('submit', function (e) {
        e.preventDefault();
        if (!equipmentId) { status(plans, 'Primero guarda el equipo arriba.', 'danger'); return; }
        status(plans, 'Guardando…', 'muted');
        post(plans.dataset.urlTpl.replace('/0/', '/' + equipmentId + '/'), new FormData(plans)).then(function (res) {
            if (!res.ok) { status(plans, res.error, 'danger'); return; }
            plans.querySelectorAll('input:checked').forEach(function (c) { c.disabled = true; });
            status(plans, '✓ ' + res.message, 'success');
        });
    });

    var otro = document.getElementById('ssOtroEquipo');
    if (otro) otro.addEventListener('click', function () {
        equipmentId = null;
        ['ssEquipo', 'ssUbicacion', 'ssRefaccion', 'ssComponente', 'ssPlanes'].forEach(function (id) {
            var f = document.getElementById(id);
            if (f) { f.reset(); status(f, ''); f.querySelectorAll('input:disabled').forEach(function (c) { c.disabled = false; }); }
        });
        root.querySelectorAll('#ssEquipo input[name="id"], #ssUbicacion input[name="id"]').forEach(function (i) { i.value = ''; });
        if (window.SAMICodeField) window.SAMICodeField.reset(document.getElementById('ssEquipo'));
        ['ssRefList', 'ssCompList'].forEach(function (id) { var l = document.getElementById(id); if (l) l.innerHTML = ''; });
        root.querySelectorAll('[data-after="ssEquipo"]').forEach(function (s) { s.classList.add('ss-locked'); });
        var ver = document.getElementById('ssVerEquipo');
        if (ver) ver.hidden = true;
        refreshSteps(document.getElementById('ssEquipo'));
        jump(document.getElementById('ss-equipo'));
        setTimeout(function () { document.getElementById('e_name').focus(); }, 500);
    });
})();
