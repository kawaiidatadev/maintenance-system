/* App del técnico (v2.23): almacenamiento en el celular y sincronización. Lo usan la página y el service worker.
 * Cada operación se guarda con un identificador único (uuid) y sus fotos; al haber red con SAMI se envía una por
 * una. El servidor reconoce el identificador, así que reenviarla nunca duplica nada. */
var SAMI_CORE = (function () {
    'use strict';
    var DB_NAME = 'sami-movil', DB_VERSION = 1, dbPromise = null, syncing = null;

    function open() {
        if (dbPromise) return dbPromise;
        dbPromise = new Promise(function (resolve, reject) {
            var req = indexedDB.open(DB_NAME, DB_VERSION);
            req.onupgradeneeded = function () {
                var db = req.result;
                if (!db.objectStoreNames.contains('ops')) db.createObjectStore('ops', {keyPath: 'id'});
                if (!db.objectStoreNames.contains('kv')) db.createObjectStore('kv');
            };
            req.onsuccess = function () { resolve(req.result); };
            req.onerror = function () { dbPromise = null; reject(req.error); };
        });
        return dbPromise;
    }
    function run(store, mode, fn) {
        return open().then(function (db) {
            return new Promise(function (resolve, reject) {
                var t = db.transaction(store, mode), s = t.objectStore(store), out;
                var r = fn(s);
                if (r) r.onsuccess = function () { out = r.result; };
                t.oncomplete = function () { resolve(out); };
                t.onerror = t.onabort = function () { reject(t.error); };
            });
        });
    }
    function get(key) { return run('kv', 'readonly', function (s) { return s.get(key); }); }
    function set(key, value) { return run('kv', 'readwrite', function (s) { return s.put(value, key); }); }
    function del(key) { return run('kv', 'readwrite', function (s) { return s.delete(key); }); }
    function ops() {
        return run('ops', 'readonly', function (s) { return s.getAll(); }).then(function (list) {
            return (list || []).sort(function (a, b) { return a.created_at < b.created_at ? -1 : 1; });
        });
    }
    function putOp(op) { return run('ops', 'readwrite', function (s) { return s.put(op); }); }
    function deleteOp(id) { return run('ops', 'readwrite', function (s) { return s.delete(id); }); }

    function uuid() {
        if (self.crypto && crypto.randomUUID) return crypto.randomUUID();
        var b = new Uint8Array(16);
        (self.crypto || {getRandomValues: function (a) { for (var i = 0; i < a.length; i++) a[i] = Math.random() * 256; return a; }}).getRandomValues(b);
        b[6] = (b[6] & 15) | 64; b[8] = (b[8] & 63) | 128;
        var h = Array.prototype.map.call(b, function (x) { return ('0' + x.toString(16)).slice(-2); }).join('');
        return h.slice(0, 8) + '-' + h.slice(8, 12) + '-' + h.slice(12, 16) + '-' + h.slice(16, 20) + '-' + h.slice(20);
    }
    function queue(kind, data, files, label) {
        var now = new Date().toISOString();
        var op = {id: uuid(), kind: kind, data: data, files: files || [], label: label || kind, created_at: now,
                  done_at: now, status: 'pendiente', message: 'Guardado en el celular; se enviará al haber red con SAMI.', tries: 0};
        return putOp(op).then(function () { return op; });
    }
    function pending() {
        return ops().then(function (list) { return list.filter(function (o) { return o.status === 'pendiente' || o.status === 'error'; }); });
    }

    function base() {
        var scope = (self.registration && self.registration.scope) || (location.origin + '/movil/');
        return scope.replace(/\/?$/, '/');
    }
    function ping(timeoutMs) {
        return get('deviceKey').then(function (key) {
            var ctrl = self.AbortController ? new AbortController() : null;
            var timer = ctrl ? setTimeout(function () { ctrl.abort(); }, timeoutMs || 4000) : null;
            return fetch(base() + 'api/ping', {headers: key ? {'X-SAMI-Device': key} : {}, cache: 'no-store',
                                               credentials: 'same-origin', signal: ctrl ? ctrl.signal : undefined})
                .then(function (r) { if (timer) clearTimeout(timer); return r.ok ? r.json() : {ok: false}; })
                .catch(function () { if (timer) clearTimeout(timer); return {ok: false}; });
        });
    }
    function sendOne(op, key) {
        var fd = new FormData();
        fd.append('op', JSON.stringify({id: op.id, kind: op.kind, data: op.data, done_at: op.done_at}));
        (op.files || []).forEach(function (f) { if (f.blob) fd.append(f.field, f.blob, f.name || 'foto.jpg'); });
        return fetch(base() + 'api/sync', {method: 'POST', body: fd, headers: {'X-SAMI-Device': key}, credentials: 'same-origin'})
            .then(function (r) {
                if (r.status === 401) { var e = new Error('unpaired'); e.unpaired = true; throw e; }
                return r.json();
            });
    }
    /* Envía todo lo pendiente. Devuelve {sent, conflicts, errors, offline, unpaired}. */
    function syncAll() {
        if (syncing) return syncing;
        syncing = Promise.all([get('deviceKey'), pending()]).then(function (v) {
            var key = v[0], list = v[1], summary = {sent: 0, conflicts: 0, errors: 0, offline: false, unpaired: !key};
            if (!key || !list.length) return summary;
            var chain = Promise.resolve();
            list.forEach(function (op) {
                chain = chain.then(function () {
                    if (summary.offline || summary.unpaired) return;
                    return sendOne(op, key).then(function (res) {
                        op.tries = (op.tries || 0) + 1;
                        op.message = res.message || '';
                        op.ref = res.ref || null;
                        op.synced_at = new Date().toISOString();
                        if (res.status === 'ok' || res.status === 'duplicate') {
                            op.status = 'enviado'; summary.sent++;
                            op.files = (op.files || []).map(function (f) { return {field: f.field, name: f.name}; });  // libera espacio
                        } else if (res.status === 'conflict') { op.status = 'conflicto'; summary.conflicts++; }
                        else { op.status = 'error'; summary.errors++; }
                        return putOp(op);
                    }).catch(function (err) {
                        if (err && err.unpaired) summary.unpaired = true; else summary.offline = true;
                    });
                });
            });
            return chain.then(function () { return set('lastSync', new Date().toISOString()); }).then(function () { return summary; });
        }).then(function (s) { syncing = null; return s; }, function (e) { syncing = null; throw e; });
        return syncing;
    }
    function cleanSent(days) {      // lo enviado se conserva unos días como constancia y luego se borra
        var limit = Date.now() - (days || 7) * 864e5;
        return ops().then(function (list) {
            return Promise.all(list.filter(function (o) { return o.status === 'enviado' && Date.parse(o.synced_at || o.created_at) < limit; })
                .map(function (o) { return deleteOp(o.id); }));
        });
    }
    return {open: open, get: get, set: set, del: del, ops: ops, putOp: putOp, deleteOp: deleteOp, queue: queue,
            pending: pending, ping: ping, syncAll: syncAll, cleanSent: cleanSent, uuid: uuid, base: base};
})();
