/* Pantalla de carga de SAMI: al abrir otra pantalla, enviar un formulario o esperar algo que tarda, todo el
   sistema se difumina y en el centro aparece el logo con su red neuronal encendiéndose.

   - Enlaces internos y formularios normales la muestran solos (tras un instante, para no parpadear si es rápido).
   - No aparece en descargas (Excel, PDF), enlaces a otra pestaña, anclas, ni donde se marque data-no-loader.
   - El texto se cambia con data-loading-text en el formulario, el botón o el enlace.
   - Para esperas hechas con fetch: SAMI_LOADER.wrap(promesa, 'Texto…') o SAMI_LOADER.show()/hide().
*/
(function () {
    'use strict';
    var el = document.getElementById('samiLoader');
    if (!el) return;
    var text = el.querySelector('.sl-text');
    var DEFAULT = text ? text.textContent : 'Cargando…';
    var timer = null, slowTimer = null, depth = 0, steps = [], started = 0;
    var sub = el.querySelector('.sl-sub');
    // Mensajes que avanzan según lo que se está haciendo, para que se note que el proceso sigue
    var FLOW = {
        save: ['Guardando cambios…', 'Enviando la información al servidor…', 'Esperando confirmación del servidor…', 'Actualizando los registros relacionados…'],
        nav: ['Actualizando información…', 'Estableciendo comunicación con el servidor…', 'Esperando respuesta del servidor…', 'Procesando datos…'],
        sync: ['Sincronizando información…', 'Esperando respuesta del servidor…', 'Procesando datos…', 'Terminando de sincronizar…']
    };
    function kindOf(msg) {
        if (!msg) return 'nav';
        var m = msg.toLowerCase();
        if (/guard|registr|envi|aplic|import|subi|crear|elimin|borr|actualiz.*registro/.test(m)) return 'save';
        if (/sincron/.test(m)) return 'sync';
        return 'nav';
    }
    function tick() {
        var secs = Math.round((Date.now() - started) / 1000), flow = FLOW[steps.kind] || FLOW.nav;
        var i = Math.min(flow.length - 1, Math.floor(secs / 3));
        if (secs >= 3 && text) text.textContent = (i === 0 && steps.first) ? steps.first : flow[i];
        if (sub) sub.textContent = secs >= 2 ? (secs + ' s' + (secs >= 12 ? ' · el servidor sigue trabajando; puedes esperar u ocultar este aviso.' : '')) : '';
    }
    var SKIP = /(\/export|\/descargar|\/download|\/plantilla|\/doc\/\d+(\?|$)|\/uploads\/|\/(excel|pdf)(\/|\?|$)|\.xlsx?(\?|$)|\.csv(\?|$)|\.pdf(\?|$)|\.zip(\?|$)|\.ics(\?|$)|[?&](formato|format)=(xlsx|pdf|csv))/i;

    function show(msg, delay, kind) {
        steps = {kind: kind || kindOf(msg), first: msg};
        if (text) text.textContent = msg || (FLOW[steps.kind] || FLOW.nav)[0] || DEFAULT;
        if (sub) sub.textContent = '';
        started = Date.now();
        clearInterval(steps.iv);
        steps.iv = setInterval(tick, 1000);
        clearTimeout(timer);
        clearTimeout(slowTimer);
        timer = setTimeout(function () {
            el.classList.add('on');
            el.setAttribute('aria-busy', 'true');
        }, delay === undefined ? 140 : delay);
        slowTimer = setTimeout(function () { el.classList.add('slow'); }, 12000);
    }

    function hide() {
        clearTimeout(timer);
        clearTimeout(slowTimer);
        if (steps && steps.iv) clearInterval(steps.iv);
        depth = 0;
        el.classList.remove('on', 'slow');
        el.removeAttribute('aria-busy');
    }

    function wrap(promise, msg) {
        depth += 1;
        show(msg, 250);
        var done = function () {
            depth = Math.max(0, depth - 1);
            if (!depth) hide();
        };
        return Promise.resolve(promise).then(function (v) { done(); return v; }, function (e) { done(); throw e; });
    }

    function sameOrigin(url) {
        try { return new URL(url, location.href).origin === location.origin; } catch (e) { return false; }
    }

    function skippedLink(a, e) {
        var href = a.getAttribute('href');
        if (!href || href.charAt(0) === '#' || /^(javascript|mailto|tel):/i.test(href)) return true;
        if (a.hasAttribute('download') || a.closest('[data-no-loader]') || a.hasAttribute('data-bs-toggle')) return true;
        if ((a.target && a.target !== '_self') || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey || e.button !== 0) return true;
        if (!sameOrigin(a.href) || SKIP.test(a.href)) return true;
        var here = location.href.split('#')[0];
        if (a.href.split('#')[0] === here && a.href.indexOf('#') > -1) return true;   // ancla en la misma página
        return false;
    }

    // Se decide después de los demás manejadores: si otro ya canceló la navegación (ventanas, popovers), no se muestra
    document.addEventListener('click', function (e) {
        var a = e.target.closest && e.target.closest('a[href]');
        if (!a || skippedLink(a, e)) return;
        setTimeout(function () {
            if (!e.defaultPrevented) show(a.getAttribute('data-loading-text'));
        }, 0);
    });

    document.addEventListener('submit', function (e) {
        var form = e.target;
        if (!form || form.hasAttribute('data-no-loader') || (form.target && form.target !== '_self')) return;
        var btn = e.submitter;
        var action = (btn && btn.getAttribute('formaction')) || form.getAttribute('action') || location.href;
        if (SKIP.test(action) || (btn && btn.hasAttribute('data-no-loader'))) return;
        setTimeout(function () {
            if (e.defaultPrevented) return;
            show((btn && btn.getAttribute('data-loading-text')) || form.getAttribute('data-loading-text'), undefined,
                 (form.method || 'get').toLowerCase() === 'post' ? 'save' : 'nav');
        }, 0);
    });

    // form.submit() desde código no dispara «submit»: también muestra la pantalla de carga
    var nativeSubmit = HTMLFormElement.prototype.submit;
    HTMLFormElement.prototype.submit = function () {
        var action = this.getAttribute('action') || location.href;
        if (!this.hasAttribute('data-no-loader') && !(this.target && this.target !== '_self') && !SKIP.test(action)) {
            show(this.getAttribute('data-loading-text'), undefined, (this.method || 'get').toLowerCase() === 'post' ? 'save' : 'nav');
        }
        return nativeSubmit.apply(this, arguments);
    };

    // Al volver con «Atrás» o si la respuesta fue una descarga, no se queda la pantalla difuminada
    window.addEventListener('pageshow', hide);
    window.addEventListener('focus', function () { if (el.classList.contains('slow')) hide(); });
    var close = el.querySelector('.sl-close');
    if (close) close.addEventListener('click', hide);

    window.SAMI_LOADER = {show: show, hide: hide, wrap: wrap, markHTML: function () {
        var svg = el.querySelector('svg');
        return svg ? svg.outerHTML : '';
    }};
})();
