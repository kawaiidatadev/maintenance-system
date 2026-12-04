/* App del técnico (v2.23): interfaz. Trabaja con lo guardado en el celular y sincroniza sola al haber red con SAMI. */
(function () {
    'use strict';
    var C = SAMI_CORE, script = document.currentScript;
    var state = {tab: 'orders', work: null, online: false, paired: false, detail: null, started: {}, timers: {}};
    var view = document.getElementById('view');

    function esc(s) {
        return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
            return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c];
        });
    }
    function toast(text, ms) {
        var t = document.getElementById('toast');
        t.textContent = text; t.style.display = 'block';
        clearTimeout(t._h); t._h = setTimeout(function () { t.style.display = 'none'; }, ms || 3500);
    }
    function fmtDate(iso) {
        if (!iso) return '';
        var d = new Date(iso.length <= 10 ? iso + 'T12:00:00' : (/[zZ+]/.test(iso.slice(-6)) ? iso : iso + 'Z'));
        return d.toLocaleString('es-MX', {day: '2-digit', month: '2-digit', hour: iso.length > 10 ? '2-digit' : undefined, minute: iso.length > 10 ? '2-digit' : undefined});
    }

    // ------------------------------------------------------------------ estado de red y pendientes
    function refreshBadges() {
        return C.ops().then(function (list) {
            var n = list.filter(function (o) { return o.status === 'pendiente' || o.status === 'error'; }).length;
            var conflicts = list.filter(function (o) { return o.status === 'conflicto'; }).length;
            var p = document.getElementById('pend');
            p.textContent = n + ' pendiente' + (n === 1 ? '' : 's') + (conflicts ? ' · ' + conflicts + ' por revisar' : '');
            p.className = 'pill' + (conflicts ? ' off' : '');
            var net = document.getElementById('net');
            net.textContent = state.online ? 'Con red SAMI' : 'Sin red';
            net.className = 'pill ' + (state.online ? 'on' : 'off');
            return n;
        });
    }
    function trySync(manual) {
        return C.ping(4000).then(function (r) {
            state.online = !!r.ok;
            if (r.ok && r.paired === false) { state.paired = false; render(); }
            if (!r.ok) { if (manual) toast('Sin red con SAMI: lo pendiente se enviará solo al conectarte a la red de la planta.'); return refreshBadges(); }
            return C.syncAll().then(function (s) {
                if (s.unpaired) { state.paired = false; render(); }
                if (s.sent || s.conflicts) toast(s.sent + ' enviado(s)' + (s.conflicts ? ' · ' + s.conflicts + ' por revisar en «Envíos»' : ''));
                else if (manual) toast('Todo está al día.');
                return loadWork(true);
            }).then(refreshBadges);
        });
    }
    function registerBackgroundSync() {
        if (!('serviceWorker' in navigator)) return;
        navigator.serviceWorker.ready.then(function (reg) {
            if (reg.sync && reg.sync.register) reg.sync.register('sami-sync').catch(function () {});
        });
    }
    function afterQueue(op, msg) {
        toast(msg || 'Guardado en el celular. Se enviará solo.');
        registerBackgroundSync();
        refreshBadges();
        trySync(false);
    }

    // ------------------------------------------------------------------ datos
    function loadWork(fromNet) {
        return C.get('work').then(function (cached) {
            if (cached) state.work = cached;
            if (!fromNet) return;
            return C.get('deviceKey').then(function (key) {
                if (!key) return;
                return fetch(C.base() + 'api/datos', {headers: {'X-SAMI-Device': key}, cache: 'no-store', credentials: 'same-origin'})
                    .then(function (r) {
                        if (r.status === 401) { state.paired = false; return null; }
                        return r.ok ? r.json() : null;
                    })
                    .then(function (data) {
                        if (!data || !data.ok) return;
                        data.fetched_at = new Date().toISOString();
                        state.work = data;
                        state.online = true;
                        return C.set('work', data);
                    }).catch(function () { state.online = false; });
            });
        }).then(function () {
            var w = state.work;
            document.getElementById('who').textContent = w ? w.user.name : '';
            document.getElementById('stamp').textContent = w && w.fetched_at ? 'Datos: ' + fmtDate(w.fetched_at) : '';
            if (!state.detail) render();
        });
    }

    // ------------------------------------------------------------------ pantallas
    function render() {
        document.querySelectorAll('#tabs button').forEach(function (b) { b.classList.toggle('act', b.dataset.tab === state.tab); });
        if (!state.paired) {
            view.innerHTML = '<div class="card"><h3>Este celular no está vinculado</h3><p class="muted">Pide a tu supervisor el ' +
                'código QR de vinculación (en SAMI: <b>App del técnico › Vincular celular</b>) y léelo con la cámara. ' +
                'Cada QR sirve una sola vez.</p></div>';
            return;
        }
        if (state.detail) return state.detail();
        if (state.tab === 'orders') return renderOrders();
        if (state.tab === 'prev') return renderPreventives();
        if (state.tab === 'incident') return renderIncident();
        return renderQueue();
    }
    function localStatus(o) {
        return state.started[o.id] && o.status === 'assigned' ? 'in_progress' : o.status;
    }
    function renderOrders() {
        var w = state.work, list = w ? w.orders : [];
        if (!list.length) { view.innerHTML = '<div class="empty">No tienes órdenes asignadas abiertas.</div>'; return; }
        view.innerHTML = list.map(function (o) {
            var st = localStatus(o);
            return '<div class="card" data-order="' + o.id + '"><h3>' + esc(o.number) + ' · ' + esc(o.equipment) + '</h3>' +
                '<div class="muted">' + esc(o.problem).slice(0, 160) + '</div>' +
                '<div style="margin-top:.35rem"><span class="tag' + (st === 'in_progress' ? ' warn' : '') + '">' +
                esc(st === 'in_progress' ? 'En proceso' : o.status_label) + '</span>' +
                (o.priority ? '<span class="tag mal">' + esc(o.priority) + '</span>' : '') +
                (o.loto ? '<span class="tag mal">LOTO</span>' : '') + '</div></div>';
        }).join('');
        view.querySelectorAll('[data-order]').forEach(function (el) {
            el.addEventListener('click', function () {
                var o = list.filter(function (x) { return String(x.id) === el.dataset.order; })[0];
                state.detail = function () { orderDetail(o); }; render(); window.scrollTo(0, 0);
            });
        });
    }
    function ppeBlock(items) {
        if (!items || !items.length) return '';
        return '<label>Equipo de protección (confírmalo)</label>' + items.map(function (p) {
            return '<div class="check"><input type="checkbox" name="ppe" value="' + p.id + '" id="ppe' + p.id + '"><label for="ppe' + p.id +
                '" style="margin:0;font-weight:400">' + esc(p.name) + '</label></div>';
        }).join('');
    }
    function photoInput(name, label, multiple) {
        return '<label>' + esc(label) + '</label><input type="file" accept="image/*" capture="environment" data-photo="' + name + '"' +
            (multiple ? ' multiple' : '') + '><div class="thumbs" data-thumbs="' + name + '"></div>';
    }
    function bindThumbs(root) {
        root.querySelectorAll('input[data-photo]').forEach(function (inp) {
            inp.addEventListener('change', function () {
                var box = root.querySelector('[data-thumbs="' + inp.dataset.photo + '"]');
                box.innerHTML = '';
                Array.prototype.forEach.call(inp.files, function (f) {
                    var img = document.createElement('img'); img.src = URL.createObjectURL(f); box.appendChild(img);
                });
            });
        });
    }
    function compress(file) {      // fotos a 1600 px JPEG: caben muchas en el celular y viajan rápido
        return new Promise(function (resolve) {
            if (!/^image\//.test(file.type)) return resolve(file);
            var img = new Image();
            img.onload = function () {
                var max = 1600, s = Math.min(1, max / Math.max(img.width, img.height));
                var c = document.createElement('canvas'); c.width = Math.round(img.width * s); c.height = Math.round(img.height * s);
                c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
                c.toBlob(function (b) { resolve(b || file); }, 'image/jpeg', 0.82);
                URL.revokeObjectURL(img.src);
            };
            img.onerror = function () { resolve(file); };
            img.src = URL.createObjectURL(file);
        });
    }
    function collectPhotos(root, nameToField) {
        var jobs = [];
        root.querySelectorAll('input[data-photo]').forEach(function (inp) {
            var field = nameToField(inp.dataset.photo);
            Array.prototype.forEach.call(inp.files, function (f, i) {
                jobs.push(compress(f).then(function (blob) {
                    return {field: field, name: (inp.dataset.photo + '_' + (i + 1) + '.jpg'), blob: blob};
                }));
            });
        });
        return Promise.all(jobs);
    }
    function checkedValues(root, name) {
        return Array.prototype.map.call(root.querySelectorAll('input[name="' + name + '"]:checked'), function (i) { return i.value; });
    }
    function allChecked(root, name) {
        var all = root.querySelectorAll('input[name="' + name + '"]');
        return Array.prototype.every.call(all, function (i) { return i.checked; });
    }
    function back() { state.detail = null; render(); window.scrollTo(0, 0); }

    function orderDetail(o) {
        var st = localStatus(o);
        var canStart = o.status === 'assigned' && !state.started[o.id];
        var canComplete = st === 'in_progress';
        view.innerHTML = '<button class="back" id="bk">‹ Órdenes</button><div class="card"><h3>' + esc(o.number) + '</h3>' +
            '<div class="muted">' + esc(o.equipment) + '</div><p>' + esc(o.problem) + '</p>' +
            (o.loto ? '<div class="notice mal">Este trabajo exige bloqueo LOTO con evidencia. Aplícalo en SAMI (tableta o PC) ' +
                'antes de iniciar; si no, la orden quedará «por revisar» al sincronizar.</div>' : '') +
            (canStart ? '<button class="btn" id="start">Iniciar orden</button>' : '') +
            (o.status === 'open' ? '<div class="notice">La orden aún no está asignada formalmente; tu supervisor debe asignarla.</div>' : '') +
            '</div>' +
            (canComplete ? '<form class="card" id="done"><h3>Terminar la orden</h3>' +
                '<label>Trabajo realizado</label><textarea name="work_performed" required>' + esc(o.work_performed) + '</textarea>' +
                '<label>Causa raíz</label><textarea name="root_cause">' + esc(o.root_cause) + '</textarea>' +
                '<label>Resolución (obligatoria)</label><textarea name="resolution" required></textarea>' +
                '<label>Horas hombre</label><input type="number" step="0.25" min="0" name="labor_hours" inputmode="decimal">' +
                '<label>Horas de paro del equipo</label><input type="number" step="0.25" min="0" name="downtime_hours" inputmode="decimal" value="0">' +
                '<label>Refacciones usadas (texto)</label><input type="text" name="parts_used">' +
                ppeBlock(o.ppe) + photoInput('evidence', 'Fotos de evidencia', true) +
                '<button class="btn ok" type="submit">Guardar y terminar</button></form>' : '');
        document.getElementById('bk').onclick = back;
        var s = document.getElementById('start');
        if (s) s.onclick = function () {
            C.queue('wo_start', {order_id: o.id}, [], 'Iniciar ' + o.number).then(function (op) {
                state.started[o.id] = true; C.set('started', state.started);
                afterQueue(op, 'Orden marcada como iniciada. Se enviará sola.'); orderDetail(o);
            });
        };
        var f = document.getElementById('done');
        if (f) {
            bindThumbs(f);
            f.onsubmit = function (e) {
                e.preventDefault();
                if (!allChecked(f, 'ppe')) { toast('Confirma todo el equipo de protección.'); return; }
                var d = {order_id: o.id, ppe_ok: checkedValues(f, 'ppe').map(Number)};
                ['work_performed', 'root_cause', 'resolution', 'labor_hours', 'downtime_hours', 'parts_used'].forEach(function (k) { d[k] = f.elements[k].value; });
                collectPhotos(f, function () { return 'evidence'; }).then(function (files) {
                    return C.queue('wo_complete', d, files, 'Terminar ' + o.number);
                }).then(function (op) {
                    o.status = 'done_local'; afterQueue(op, 'Orden guardada como terminada. Se enviará sola.'); back();
                });
            };
        }
    }

    function renderPreventives() {
        var w = state.work, list = w ? w.preventives : [];
        if (!list.length) { view.innerHTML = '<div class="empty">No tienes preventivos para los próximos días.</div>'; return; }
        view.innerHTML = list.map(function (p, i) {
            var cls = p.days < 0 ? 'mal' : p.days <= 2 ? 'warn' : 'ok';
            return '<div class="card" data-prev="' + i + '"><h3>' + esc(p.group) + '</h3><div class="muted">' + esc(p.equipment) + '</div>' +
                '<div style="margin-top:.35rem"><span class="tag ' + cls + '">' + esc(p.state) + ' · ' + esc(fmtDate(p.due)) + '</span>' +
                '<span class="tag">' + p.activities.length + ' actividad(es)</span>' + (p.loto ? '<span class="tag mal">LOTO</span>' : '') +
                (state.done && state.done[p.key] ? '<span class="tag ok">Guardado</span>' : '') + '</div></div>';
        }).join('');
        view.querySelectorAll('[data-prev]').forEach(function (el) {
            el.addEventListener('click', function () {
                var p = list[+el.dataset.prev];
                state.timers[p.key] = state.timers[p.key] || Date.now();
                state.detail = function () { preventiveDetail(p); }; render(); window.scrollTo(0, 0);
            });
        });
    }
    function preventiveDetail(p) {
        var qr = state.work && state.work.rules && state.work.rules.qr_required;
        var html = '<button class="back" id="bk">‹ Preventivos</button><form class="card" id="pf"><h3>' + esc(p.group) + '</h3>' +
            '<div class="muted">' + esc(p.equipment) + ' · ' + esc(p.frequency || '') + '</div>' +
            (p.loto ? '<div class="notice mal">Requiere bloqueo LOTO con evidencia: aplícalo en SAMI antes; si no, quedará «por revisar».</div>' : '');
        p.activities.forEach(function (a) {
            html += '<div class="act"><div class="check"><input type="checkbox" name="done" value="' + a.id + '" id="a' + a.id + '">' +
                '<label for="a' + a.id + '" style="margin:0">' + esc(a.name) + '</label></div>' +
                (a.instructions ? '<div class="muted">' + esc(a.instructions) + '</div>' : '');
            if (a.unit) {
                var range = (a.min != null ? 'mín ' + a.min : '') + (a.max != null ? ' máx ' + a.max : '');
                if (a.points && a.points.length) {
                    a.points.forEach(function (pt) {
                        html += '<label>' + esc(pt.label) + ' (' + esc(a.unit) + ')</label><input type="text" inputmode="decimal" data-point="' + a.id + '_' + pt.id + '">';
                    });
                } else {
                    html += '<label>Valor medido (' + esc(a.unit) + ') <span class="muted">' + esc(range) + '</span></label>' +
                        '<input type="text" inputmode="decimal" data-measure="' + a.id + '" data-unit="' + esc(a.unit) + '">';
                }
                if (a.photo) html += photoInput('photo_' + a.id, 'Foto de la medición (obligatoria)', false);
            }
            (a.parts || []).forEach(function (pt) {
                html += '<label>Consumo: ' + esc(pt.name) + '</label><input type="number" step="0.01" min="0" data-part="' + pt.id + '" value="' + (pt.qty || 0) + '">';
            });
            html += '</div>';
        });
        html += (qr ? '<label>Código QR del equipo (presencia en sitio)</label><input type="text" name="qr" placeholder="Escanéalo o escribe el código">' +
                (('BarcodeDetector' in window) ? '<button type="button" class="btn sec" id="scan">Escanear QR con la cámara</button>' : '') : '') +
            '<label>Observaciones</label><textarea name="notes"></textarea>' + ppeBlock(p.ppe) +
            photoInput('evidence', 'Fotos generales (opcional)', true) +
            '<button class="btn ok" type="submit">Guardar preventivo</button></form>';
        view.innerHTML = html;
        document.getElementById('bk').onclick = back;
        var f = document.getElementById('pf');
        bindThumbs(f);
        var scan = document.getElementById('scan');
        if (scan) scan.onclick = function () { scanQr(function (text) { f.elements.qr.value = text; }); };
        f.onsubmit = function (e) {
            e.preventDefault();
            var done = checkedValues(f, 'done').map(Number);
            if (!done.length) { toast('Marca al menos una actividad realizada.'); return; }
            if (!allChecked(f, 'ppe')) { toast('Confirma todo el equipo de protección.'); return; }
            var d = {group_id: p.group_id, equipment_id: p.equipment_id, completed: done, measurements: {}, units: {}, points: {},
                     consumed: {}, ppe_ok: checkedValues(f, 'ppe').map(Number), notes: f.elements.notes.value,
                     total_seconds: Math.round((Date.now() - (state.timers[p.key] || Date.now())) / 1000), qr: f.elements.qr ? f.elements.qr.value : ''};
            var missing = [];
            f.querySelectorAll('[data-measure]').forEach(function (i) {
                d.measurements[i.dataset.measure] = i.value; d.units[i.dataset.measure] = i.dataset.unit;
                if (done.indexOf(+i.dataset.measure) >= 0 && !i.value.trim()) missing.push('valor medido');
            });
            f.querySelectorAll('[data-point]').forEach(function (i) {
                d.points[i.dataset.point] = i.value;
                if (done.indexOf(+i.dataset.point.split('_')[0]) >= 0 && !i.value.trim()) missing.push('lectura');
            });
            p.activities.forEach(function (a) {
                if (a.photo && done.indexOf(a.id) >= 0) {
                    var inp = f.querySelector('[data-photo="photo_' + a.id + '"]');
                    if (!inp || !inp.files.length) missing.push('foto de ' + a.name);
                }
            });
            f.querySelectorAll('[data-part]').forEach(function (i) { if (+i.value > 0) d.consumed[i.dataset.part] = i.value; });
            if (missing.length) { toast('Falta: ' + missing.slice(0, 3).join(', ') + '.', 5000); return; }
            collectPhotos(f, function (name) { return name; }).then(function (files) {
                return C.queue('preventive', d, files, p.group + ' · ' + p.equipment);
            }).then(function (op) {
                state.done = state.done || {}; state.done[p.key] = op.id; C.set('doneLocal', state.done);
                delete state.timers[p.key];
                afterQueue(op, 'Preventivo guardado en el celular. Se enviará solo.'); back();
            });
        };
    }
    function scanQr(onText) {
        var overlay = document.createElement('div');
        overlay.style.cssText = 'position:fixed;inset:0;background:#000;z-index:20;display:flex;flex-direction:column';
        overlay.innerHTML = '<video playsinline style="flex:1;width:100%;object-fit:cover"></video><button class="btn mal" style="margin:0;border-radius:0">Cerrar</button>';
        document.body.appendChild(overlay);
        var video = overlay.querySelector('video'), stream = null, stop = false;
        function close() { stop = true; if (stream) stream.getTracks().forEach(function (t) { t.stop(); }); overlay.remove(); }
        overlay.querySelector('button').onclick = close;
        navigator.mediaDevices.getUserMedia({video: {facingMode: 'environment'}}).then(function (s) {
            stream = s; video.srcObject = s; video.play();
            var det = new window.BarcodeDetector({formats: ['qr_code']});
            (function loop() {
                if (stop) return;
                det.detect(video).then(function (codes) {
                    if (codes.length) { onText(codes[0].rawValue); toast('QR leído.'); close(); } else setTimeout(loop, 300);
                }).catch(function () { setTimeout(loop, 500); });
            })();
        }).catch(function () { toast('No se pudo abrir la cámara.'); close(); });
    }

    function renderIncident() {
        var w = state.work || {equipment: [], rules: {}};
        view.innerHTML = '<form class="card" id="inc"><h3>Reportar un aviso</h3>' +
            '<label>¿Qué pasa? (título)</label><input type="text" name="title" required maxlength="200">' +
            '<label>Descripción</label><textarea name="description"></textarea>' +
            '<label>Equipo</label><input type="search" name="equipment" list="eqlist" placeholder="Busca por código o nombre">' +
            '<datalist id="eqlist">' + (w.equipment || []).map(function (e) { return '<option value="' + esc(e.label) + '">'; }).join('') + '</datalist>' +
            '<label>Urgencia</label><select name="priority"><option value="low">Baja</option><option value="medium" selected>Media</option>' +
            '<option value="high">Alta</option><option value="critical">Crítica</option></select>' +
            '<div class="check"><input type="checkbox" name="affects_production" id="ap"><label for="ap" style="margin:0;font-weight:400">Afecta producción</label></div>' +
            '<div class="check"><input type="checkbox" name="safety_risk" id="sr"><label for="sr" style="margin:0;font-weight:400">Hay riesgo de seguridad</label></div>' +
            photoInput('photos', 'Fotos' + (w.rules && w.rules.incident_photo ? ' (obligatoria al menos una)' : ''), true) +
            '<button class="btn" type="submit">Guardar aviso</button></form>';
        var f = document.getElementById('inc');
        bindThumbs(f);
        f.onsubmit = function (e) {
            e.preventDefault();
            var photos = f.querySelector('[data-photo="photos"]');
            if (w.rules && w.rules.incident_photo && !photos.files.length) { toast('Agrega al menos una foto.'); return; }
            var label = f.elements.equipment.value, eq = (w.equipment || []).filter(function (x) { return x.label === label; })[0];
            var d = {title: f.elements.title.value, description: f.elements.description.value, priority: f.elements.priority.value,
                     equipment_id: eq ? eq.id : '', location: eq ? '' : label,
                     affects_production: f.elements.affects_production.checked ? '1' : '', safety_risk: f.elements.safety_risk.checked ? '1' : ''};
            collectPhotos(f, function () { return 'files'; }).then(function (files) {
                return C.queue('incident', d, files, 'Aviso: ' + d.title);
            }).then(function (op) { afterQueue(op, 'Aviso guardado. Se enviará solo.'); f.reset(); f.querySelector('.thumbs').innerHTML = ''; });
        };
    }

    function renderQueue() {
        C.ops().then(function (list) {
            var html = '<button class="btn" id="sync">Sincronizar ahora</button>' +
                '<p class="muted">Lo que guardas sin red se envía solo cuando el celular vuelve a la red de la planta. ' +
                'Lo «por revisar» necesita que una persona decida (por ejemplo, la orden ya la cerró otro).</p>';
            if (!list.length) html += '<div class="empty">No hay envíos.</div>';
            list.slice().reverse().forEach(function (o) {
                html += '<div class="card op"><span class="st ' + o.status + '">' + esc({pendiente: 'Pendiente', enviado: 'Enviado',
                    conflicto: 'Por revisar', error: 'Reintentará'}[o.status] || o.status) + '</span><div style="flex:1"><b>' + esc(o.label) +
                    '</b><div class="muted">' + esc(fmtDate(o.created_at)) + (o.ref ? ' · ' + esc(o.ref) : '') + '</div>' +
                    (o.message ? '<div class="muted">' + esc(o.message) + '</div>' : '') +
                    (o.status === 'conflicto' ? '<button class="btn sec" data-retry="' + o.id + '">Reintentar</button>' +
                        '<button class="btn mal" data-drop="' + o.id + '">Quitar del celular</button>' : '') + '</div></div>';
            });
            view.innerHTML = html;
            document.getElementById('sync').onclick = function () { trySync(true).then(renderQueue); };
            view.querySelectorAll('[data-retry]').forEach(function (b) {
                b.onclick = function () {
                    list.forEach(function (o) { if (o.id === b.dataset.retry) { o.status = 'pendiente'; C.putOp(o).then(function () { trySync(true).then(renderQueue); }); } });
                };
            });
            view.querySelectorAll('[data-drop]').forEach(function (b) {
                b.onclick = function () {
                    if (confirm('¿Quitar esta captura del celular? No se enviará a SAMI.')) C.deleteOp(b.dataset.drop).then(renderQueue).then(refreshBadges);
                };
            });
        });
    }

    // ------------------------------------------------------------------ arranque
    document.getElementById('tabs').addEventListener('click', function (e) {
        var b = e.target.closest('button[data-tab]');
        if (!b) return;
        state.tab = b.dataset.tab; state.detail = null; render(); window.scrollTo(0, 0);
    });
    window.addEventListener('online', function () { trySync(false); });
    document.addEventListener('visibilitychange', function () { if (!document.hidden) trySync(false); });
    setInterval(function () {        // con pendientes, prueba cada 20 s si ya hay red con SAMI
        C.pending().then(function (list) { if (list.length || !state.online) trySync(false); });
    }, 20000);
    if ('serviceWorker' in navigator && script) {
        navigator.serviceWorker.register(script.dataset.sw, {scope: script.dataset.scope}).catch(function () {
            toast('Sin conexión cifrada de confianza la app no se guarda para abrirse sin red. Instala el certificado de SAMI.', 6000);
        });
        navigator.serviceWorker.addEventListener('message', function (e) {
            if (e.data && e.data.type === 'synced') { refreshBadges(); if (state.tab === 'queue' && !state.detail) renderQueue(); }
        });
    }
    Promise.all([C.get('deviceKey'), C.get('started'), C.get('doneLocal')]).then(function (v) {
        state.paired = !!v[0]; state.started = v[1] || {}; state.done = v[2] || {};
        return loadWork(false);
    }).then(function () {
        render(); refreshBadges();
        return C.cleanSent(7).then(function () { return trySync(false); });
    });
})();
