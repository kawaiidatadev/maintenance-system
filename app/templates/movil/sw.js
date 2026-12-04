/* Service worker de la app del técnico (v{{ version }}): guarda la app en el celular para abrirla sin red y
 * envía lo pendiente en cuanto el celular vuelve a la red de SAMI (sincronización en segundo plano). */
importScripts('{{ url_for("static", filename="movil/core.js") }}?v={{ version }}');
var CACHE = 'sami-movil-{{ version }}';
var SHELL = [
    '{{ url_for("movil.app_shell") }}',
    '{{ url_for("static", filename="movil/core.js") }}?v={{ version }}',
    '{{ url_for("static", filename="movil/app.js") }}?v={{ version }}',
    '{{ url_for("movil.manifest") }}',
    '{{ url_for("movil.icon", size=192) }}',
    '{{ url_for("movil.icon", size=512) }}'
];

self.addEventListener('install', function (event) {
    event.waitUntil(caches.open(CACHE).then(function (c) { return c.addAll(SHELL); }).then(function () { return self.skipWaiting(); }));
});
self.addEventListener('activate', function (event) {
    event.waitUntil(caches.keys().then(function (keys) {
        return Promise.all(keys.filter(function (k) { return k.indexOf('sami-movil-') === 0 && k !== CACHE; })
            .map(function (k) { return caches.delete(k); }));
    }).then(function () { return self.clients.claim(); }));
});
self.addEventListener('fetch', function (event) {
    var req = event.request, url = new URL(req.url);
    if (req.method !== 'GET' || url.origin !== location.origin) return;
    if (url.pathname.indexOf('/movil/api/') === 0 || url.pathname.indexOf('/movil/vincular') === 0) return;   // siempre a la red
    if (req.mode === 'navigate') {            // la app: primero la red (versión nueva), si no hay, la guardada
        event.respondWith(fetch(req).then(function (resp) {
            if (resp.ok && url.pathname === '{{ url_for("movil.app_shell") }}') {
                var copy = resp.clone();
                caches.open(CACHE).then(function (c) { c.put('{{ url_for("movil.app_shell") }}', copy); });
            }
            return resp;
        }).catch(function () { return caches.match('{{ url_for("movil.app_shell") }}'); }));
        return;
    }
    event.respondWith(caches.match(req).then(function (hit) { return hit || fetch(req); }));
});
function notify(summary) {
    return self.clients.matchAll({includeUncontrolled: true}).then(function (list) {
        list.forEach(function (c) { c.postMessage({type: 'synced', summary: summary}); });
    });
}
self.addEventListener('sync', function (event) {
    // si SAMI no responde todavía, se rechaza para que el sistema lo reintente más tarde por su cuenta
    if (event.tag === 'sami-sync') event.waitUntil(SAMI_CORE.syncAll().then(function (s) {
        return notify(s).then(function () { if (s.offline) throw new Error('SAMI no responde todavía'); });
    }));
});
self.addEventListener('message', function (event) {
    if (event.data === 'sync') event.waitUntil(SAMI_CORE.syncAll().then(notify));
});
