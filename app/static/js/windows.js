/* Ventanas emergentes estilo SAP.
 *
 * En la página normal: los enlaces del contenido que llevan a un detalle, alta o edición se abren en una ventana
 * encima de la sección (no se cambia de página). Dentro de una ventana, los enlaces a otro registro abren otra
 * ventana apilada encima (las «flechitas»), con una ruta arriba para regresar. Al guardar, la ventana muestra el
 * resultado; al cerrarla, la pantalla de atrás se actualiza sola.
 *
 * Siguen yendo a página completa: el menú, las pestañas de área, las migas de pan, descargas (Excel/PDF),
 * enlaces con target, data-post, data-bs-toggle o data-no-window, y Ctrl/Shift/clic central (pestaña nueva).
 * Cada persona puede apagarlo en su menú de usuario («Abrir detalles en ventanas»).
 */
(function () {
    'use strict';
    var STORE = 'sami.windows';
    var FLASH = 'sami.windowFlash';
    var SKIP_PATH = /\.(xlsx|xlsm|xls|csv|pdf|zip|ics|png|jpe?g|gif|svg|docx?|txt|json)$|\/(export|download|descargar|pdf|print|imprimir|labels|logout|login)(\/|$)|\/doc\/\d+$|\/uploads\/|\/env\/|\/auth\/|plantilla/i;
    var SKIP_QUERY = /(^|[?&])(export|formato|download)=/i;

    function enabled() {
        try { return localStorage.getItem(STORE) !== 'off'; } catch (e) { return true; }
    }

    function sameOrigin(url) { return url.origin === window.location.origin; }

    function eligible(a, e) {
        if (!a || e.defaultPrevented || e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return null;
        var raw = a.getAttribute('href');
        if (!raw || raw.charAt(0) === '#' || /^(javascript|mailto|tel):/i.test(raw)) return null;
        if (a.target || a.hasAttribute('download') || a.hasAttribute('data-post') || a.hasAttribute('data-bs-toggle')
            || a.closest('[data-no-window]') || a.closest('.dropdown-menu .dropdown-header')) return null;
        var url;
        try { url = new URL(a.href, window.location.href); } catch (err) { return null; }
        if (!sameOrigin(url) || SKIP_PATH.test(url.pathname) || SKIP_QUERY.test(url.search)) return null;
        return url;
    }

    function cleanTitle(doc) {
        // El encabezado de la pantalla dice más que el título de la pestaña (que a veces es el nombre de la empresa)
        var text = '';
        ['main h1', 'main h2', 'main h3', 'main .card-header h4', 'main h4'].some(function (sel) {
            var h = doc && doc.querySelector(sel);
            text = h ? h.textContent.replace(/\s+/g, ' ').trim() : '';
            return !!text;
        });
        if (!text) text = ((doc && doc.title) || '').split(' · SAMI')[0].trim();
        return (text.length > 70 ? text.slice(0, 67) + '…' : text) || 'SAMI';
    }

    // ------------------------------------------------------------------------------------------------------
    // Dentro de una ventana
    // ------------------------------------------------------------------------------------------------------
    var host = null;
    try { if (window.self !== window.top && window.parent.SamiWindows) host = window.parent.SamiWindows; } catch (e) { host = null; }

    if (host) {
        document.documentElement.classList.add('sami-window');
        document.addEventListener('click', function (e) {
            var a = e.target.closest('a[href]');
            var url = eligible(a, e);
            if (!url) return;
            e.preventDefault();
            if (url.pathname === window.location.pathname) {           // misma pantalla (filtros, páginas, orden)
                window.location.href = url.href;
                return;
            }
            if (host.isSection(url)) {
                var label = (a.textContent || '').trim();
                if (/^(cancelar|volver|regresar|cerrar|atr[aá]s)/i.test(label) || a.classList.contains('btn-secondary')
                    || a.classList.contains('btn-outline-secondary')) {
                    host.closeFrom(window);                             // «Cancelar»: sólo cierra esta ventana
                } else {
                    host.navigate(url.href);                            // ir a otra sección: cierra todo y cambia de página
                }
                return;
            }
            host.open(url.href, (a.getAttribute('title') || a.textContent || '').trim(), window);
        });
        document.addEventListener('submit', function (e) {
            if (!e.defaultPrevented) host.markSubmitted(window);
        });
        document.addEventListener('keydown', function (e) {
            if (e.key === 'Escape' && !document.querySelector('.modal.show, .select2-container--open, .dropdown-menu.show')) {
                host.closeFrom(window);
            }
        });
        return;
    }

    // ------------------------------------------------------------------------------------------------------
    // Página principal: administrador de ventanas
    // ------------------------------------------------------------------------------------------------------
    var stack = [];
    var root = null;
    var sections = null;

    function sectionPaths() {
        if (sections) return sections;
        sections = {};
        document.querySelectorAll('#samiSidebar a[href], .ws-bar a[href], .navbar a[href], .breadcrumb a[href]').forEach(function (a) {
            try {
                var u = new URL(a.href, window.location.href);
                if (sameOrigin(u)) sections[u.pathname.replace(/\/$/, '') || '/'] = true;
            } catch (e) { /* enlace raro: se ignora */ }
        });
        sections[window.location.pathname.replace(/\/$/, '') || '/'] = true;   // la sección donde estás
        return sections;
    }

    function isSection(url) {
        return !!sectionPaths()[url.pathname.replace(/\/$/, '') || '/'];
    }

    function ensureRoot() {
        if (root) return root;
        root = document.createElement('div');
        root.id = 'samiWindows';
        root.innerHTML = '<div class="sw-backdrop"></div>';
        root.querySelector('.sw-backdrop').addEventListener('click', function () { closeTop(); });
        document.body.appendChild(root);
        return root;
    }

    function trail() {
        return stack.map(function (w) { return w.title; });
    }

    function renderHeaders() {
        stack.forEach(function (w, i) {
            var crumbs = w.el.querySelector('.sw-crumbs');
            crumbs.innerHTML = '';
            trail().slice(0, i + 1).forEach(function (t, j) {
                var b = document.createElement(j < i ? 'button' : 'span');
                b.className = j < i ? 'sw-crumb btn btn-link btn-sm p-0' : 'sw-crumb sw-current';
                b.textContent = t;
                if (j < i) {
                    b.type = 'button';
                    b.title = 'Regresar a esta ventana';
                    b.addEventListener('click', function () { closeAbove(j); });
                }
                crumbs.appendChild(b);
                if (j < i) {
                    var sep = document.createElement('i');
                    sep.className = 'fas fa-chevron-right sw-sep';
                    crumbs.appendChild(sep);
                }
            });
            w.el.style.setProperty('--sw-depth', i);
            w.el.classList.toggle('sw-behind', i < stack.length - 1);
        });
        if (root) root.classList.toggle('sw-open', stack.length > 0);
        document.documentElement.classList.toggle('sw-lock', stack.length > 0);
    }

    function open(href, label, opener, opts) {
        ensureRoot();
        if (stack.length >= 8) closeAbove(stack.length - 2);   // límite razonable de ventanas apiladas
        var el = document.createElement('section');
        el.className = 'sw-win';
        el.setAttribute('role', 'dialog');
        el.setAttribute('aria-modal', 'true');
        el.innerHTML =
            '<header class="sw-head">' +
            '  <button type="button" class="sw-btn sw-back" title="Atrás (Esc cierra)"><i class="fas fa-arrow-left"></i></button>' +
            '  <nav class="sw-crumbs" aria-label="Ventanas abiertas"></nav>' +
            '  <div class="sw-tools">' +
            '    <a class="sw-btn sw-tab" target="_blank" rel="noopener" title="Abrir en una pestaña"><i class="fas fa-up-right-from-square"></i></a>' +
            '    <button type="button" class="sw-btn sw-max" title="Maximizar"><i class="fas fa-expand"></i></button>' +
            '    <button type="button" class="sw-btn sw-close" title="Cerrar (Esc)"><i class="fas fa-xmark"></i></button>' +
            '  </div>' +
            '</header>' +
            '<div class="sw-body"><div class="sw-loading">' + ((window.SAMI_LOADER && window.SAMI_LOADER.markHTML()) || '<div class="spinner-border text-primary" role="status"></div>') + '</div>' +
            '<iframe title="Ventana" loading="eager"></iframe></div>';
        var w = {el: el, frame: el.querySelector('iframe'), title: label || 'Cargando…', loads: 0, submitted: false, dirty: false,
                 href: href, onClose: opts && opts.onClose};
        el.querySelector('.sw-tab').href = href;
        el.querySelector('.sw-close').addEventListener('click', function () { close(w); });
        el.querySelector('.sw-max').addEventListener('click', function () {
            var on = el.classList.toggle('sw-maximized');
            this.innerHTML = on ? '<i class="fas fa-compress"></i>' : '<i class="fas fa-expand"></i>';
            this.title = on ? 'Restaurar' : 'Maximizar';
        });
        el.querySelector('.sw-back').addEventListener('click', function () {
            if (w.loads > 1) {
                try { w.frame.contentWindow.history.back(); return; } catch (e) { /* sin historial: se cierra */ }
            }
            close(w);
        });
        w.frame.addEventListener('load', function () { onLoad(w); });
        stack.push(w);
        root.appendChild(el);
        renderHeaders();
        w.frame.src = href;
        return w;
    }

    function onLoad(w) {
        w.loads += 1;
        w.el.classList.add('sw-ready');
        var doc;
        try { doc = w.frame.contentDocument; } catch (e) { doc = null; }
        if (!doc) return;
        var loc = w.frame.contentWindow.location;
        w.title = cleanTitle(doc);
        w.el.querySelector('.sw-tab').href = loc.href;
        // Tras guardar, si la página regresó a una sección (p. ej. el listado), se cierra la ventana y se
        // actualiza la pantalla de atrás mostrando el mensaje que dio el sistema.
        if (w.submitted) {
            w.dirty = true;
            w.submitted = false;
            var url = new URL(loc.href);
            if (isSection(url) && stack.indexOf(w) === stack.length - 1) {
                var msgs = Array.prototype.map.call(doc.querySelectorAll('main > .alert.alert-dismissible'), function (a) {
                    return {cls: (a.className.match(/alert-(success|danger|warning|info)/) || [, 'info'])[1],
                            text: a.textContent.trim()};
                }).filter(function (m) { return m.text; });
                close(w, msgs);
                return;
            }
        }
        // Si la sesión venció, la ventana muestra el inicio de sesión: mejor llevar toda la página ahí.
        if (/\/auth\/login/.test(loc.pathname)) { navigate(loc.href); return; }
        renderHeaders();
        try { w.frame.contentWindow.focus(); } catch (e) { /* nada */ }
    }

    function close(w, messages) {
        var i = stack.indexOf(w);
        if (i < 0) return;
        var dirty = stack.slice(i).some(function (x) { return x.dirty || x.submitted; });
        stack.slice(i).forEach(function (x) { x.el.remove(); });
        stack.length = i;
        renderHeaders();
        if (w.onClose) {                                          // quien la abrió decide (p. ej. botón «+»)
            try { w.onClose(dirty, messages || []); } catch (e) { /* nada */ }
            if (dirty && messages && messages.length) toast(messages);
            return;
        }
        if (!dirty) return;
        if (stack.length) {                                       // actualiza la ventana de abajo
            var below = stack[stack.length - 1];
            below.dirty = true;
            try { below.frame.contentWindow.location.reload(); } catch (e) { /* nada */ }
            if (messages && messages.length) toast(messages);
        } else {
            try { sessionStorage.setItem(FLASH, JSON.stringify(messages || [])); } catch (e) { /* nada */ }
            window.location.reload();
        }
    }

    function closeTop() { if (stack.length) close(stack[stack.length - 1]); }
    function closeAbove(index) { if (stack[index + 1]) close(stack[index + 1]); }

    function frameIndex(win) {
        for (var i = 0; i < stack.length; i++) { if (stack[i].frame.contentWindow === win) return i; }
        return -1;
    }

    function navigate(href) {
        stack.forEach(function (x) { x.el.remove(); });
        stack.length = 0;
        renderHeaders();
        window.location.href = href;
    }

    function toast(messages) {
        var box = document.getElementById('swToasts');
        if (!box) {
            box = document.createElement('div');
            box.id = 'swToasts';
            document.body.appendChild(box);
        }
        messages.forEach(function (m) {
            var t = document.createElement('div');
            t.className = 'alert alert-' + (m.cls || 'info') + ' alert-dismissible shadow fade show';
            t.setAttribute('role', 'status');
            t.textContent = m.text;
            var x = document.createElement('button');
            x.type = 'button';
            x.className = 'btn-close';
            x.setAttribute('data-bs-dismiss', 'alert');
            x.setAttribute('aria-label', 'Cerrar');
            t.appendChild(x);
            box.appendChild(t);
            setTimeout(function () { t.classList.remove('show'); setTimeout(function () { t.remove(); }, 400); }, 7000);
        });
    }

    window.SamiWindows = {
        open: function (href, label, opener, opts) { return open(href, label, opener, opts); },
        isSection: isSection,
        navigate: navigate,
        closeFrom: function (win) { var i = frameIndex(win); if (i >= 0) close(stack[i]); },
        markSubmitted: function (win) { var i = frameIndex(win); if (i >= 0) stack[i].submitted = true; },
        closeTop: closeTop,
        count: function () { return stack.length; }
    };

    // Mensajes que dejó una ventana al guardar (antes de recargar la página)
    try {
        var pending = JSON.parse(sessionStorage.getItem(FLASH) || 'null');
        sessionStorage.removeItem(FLASH);
        if (pending && pending.length) document.addEventListener('DOMContentLoaded', function () { toast(pending); });
    } catch (e) { /* nada */ }

    document.addEventListener('click', function (e) {
        if (!enabled()) return;
        var a = e.target.closest('a[href]');
        if (!a || !a.closest('main.sami-main') || a.closest('.breadcrumb, .pagination, .nav-tabs, .nav-pills, [role=tablist]')) return;
        var url = eligible(a, e);
        if (!url || isSection(url)) return;
        e.preventDefault();
        open(url.href, (a.getAttribute('title') || a.textContent || '').trim());
    });

    document.addEventListener('keydown', function (e) {
        if (e.key === 'Escape' && stack.length && !document.querySelector('.modal.show')) closeTop();
    });

    // Interruptor en el menú del usuario
    document.addEventListener('DOMContentLoaded', function () {
        var t = document.getElementById('samiWinToggle');
        if (!t) return;
        var paint = function () { t.querySelector('[data-state]').textContent = enabled() ? 'sí' : 'no'; };
        paint();
        t.addEventListener('click', function (e) {
            e.preventDefault();
            try { localStorage.setItem(STORE, enabled() ? 'off' : 'on'); } catch (err) { /* nada */ }
            paint();
        });
    });
})();
