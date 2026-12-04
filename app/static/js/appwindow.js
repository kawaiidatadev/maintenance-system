/* SAMI como aplicación (v2.23): «Nueva ventana» para trabajar en varias cosas a la vez y pantalla completa sin bordes.
 * En la PC donde corre SAMI la nueva ventana la abre el servidor (ventana de aplicación maximizada, misma sesión);
 * desde otro equipo se abre una ventana emergente del navegador con la misma página. */
(function () {
    'use strict';
    var script = document.currentScript;
    var endpoint = script ? script.getAttribute('data-new-window') : null;

    function popup(path) {
        var w = Math.max(900, Math.round(screen.availWidth * 0.85)), h = Math.max(600, Math.round(screen.availHeight * 0.85));
        var win = window.open(path, '_blank', 'popup=yes,width=' + w + ',height=' + h + ',left=40,top=30');
        if (!win) window.open(path, '_blank');
    }

    function newWindow() {
        var path = location.pathname + location.search;
        if (!endpoint) { popup(path); return; }
        var body = new FormData();
        body.append('path', path);
        fetch(endpoint, {method: 'POST', body: body, credentials: 'same-origin'})
            .then(function (r) { return r.ok ? r.json() : {opened: false}; })
            .then(function (data) { if (!data.opened) popup(path); })
            .catch(function () { popup(path); });
    }

    function toggleFullscreen() {
        var d = document;
        if (d.fullscreenElement) { d.exitFullscreen && d.exitFullscreen(); return; }
        var el = d.documentElement;
        if (el.requestFullscreen) el.requestFullscreen().catch(function () {});
    }

    function syncIcon() {
        var btn = document.getElementById('samiFullscreen');
        if (!btn) return;
        var i = btn.querySelector('i');
        if (i) i.className = 'fas ' + (document.fullscreenElement ? 'fa-compress' : 'fa-expand');
        btn.title = document.fullscreenElement ? 'Salir de pantalla completa (F11 o Esc)' : 'Pantalla completa, sin bordes (F11)';
    }

    document.addEventListener('DOMContentLoaded', function () {
        var nw = document.getElementById('samiNewWindow');
        if (nw) nw.addEventListener('click', newWindow);
        var fs = document.getElementById('samiFullscreen');
        if (fs) fs.addEventListener('click', toggleFullscreen);
        document.addEventListener('fullscreenchange', syncIcon);
    });
    window.SAMI_APPWINDOW = {newWindow: newWindow, toggleFullscreen: toggleFullscreen};
})();
