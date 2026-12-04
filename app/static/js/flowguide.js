/* Recorridos dinámicos (v2.23).
 * - Clic en el PASO ACTUAL (o «Completar el paso actual» / «Llévame a lo que falta»): desplaza la página hasta la zona
 *   donde se completa, ilumina el formulario, sus botones y los campos por llenar, y pone el cursor en el primero
 *   vacío. Si el paso se hace en otra página, va ahí con ?guia=… y allá se ilumina lo mismo.
 * - Clic en un paso HECHO: abre el documento de origen o el renglón del historial (quién, cuándo, comentario).
 * Cualquier página acepta ?guia=<selector CSS> para llegar con los campos iluminados. */
(function () {
    'use strict';
    var STYLE = '.sami-guide-glow{outline:3px solid #f59f00!important;outline-offset:3px;border-radius:.4rem;' +
        'box-shadow:0 0 0 8px rgba(245,159,0,.18)!important;animation:samiGuidePulse 1.2s ease-in-out 4;scroll-margin:120px}' +
        '.sami-guide-field{background:#fff8e1!important;border-color:#f59f00!important;box-shadow:0 0 0 .2rem rgba(245,159,0,.35)!important}' +
        '@keyframes samiGuidePulse{0%,100%{box-shadow:0 0 0 4px rgba(245,159,0,.15)}50%{box-shadow:0 0 0 12px rgba(245,159,0,.35)}}' +
        '.sami-guide-tip{position:fixed;z-index:2000;left:50%;bottom:22px;transform:translateX(-50%);max-width:min(92vw,560px);' +
        'background:#212529;color:#fff;padding:.55rem .9rem;border-radius:.5rem;font-size:.9rem;box-shadow:0 6px 24px rgba(0,0,0,.25)}' +
        '.sami-node-link{cursor:pointer}.sami-node-link:hover{filter:brightness(.97);transform:translateY(-1px)}' +
        '.sami-node .n-go{margin-top:.25rem;opacity:.8}';

    function addStyle() {
        if (document.getElementById('samiGuideStyle')) return;
        var s = document.createElement('style');
        s.id = 'samiGuideStyle';
        s.textContent = STYLE;
        document.head.appendChild(s);
    }
    function query(sel) {
        if (!sel) return [];
        try { return Array.prototype.slice.call(document.querySelectorAll(sel)); } catch (e) { return []; }
    }
    function isVisible(el) { return !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length); }
    function openParents(el) {                      // <details> cerrados, pestañas y colapsables que lo esconden
        for (var p = el.parentElement; p; p = p.parentElement) {
            if (p.tagName === 'DETAILS' && !p.open) p.open = true;
            if (p.classList && p.classList.contains('collapse') && !p.classList.contains('show') && window.bootstrap) {
                try { window.bootstrap.Collapse.getOrCreateInstance(p).show(); } catch (e) { /* nada */ }
            }
            if (p.classList && p.classList.contains('tab-pane') && !p.classList.contains('active') && p.id && window.bootstrap) {
                var trigger = document.querySelector('[data-bs-target="#' + p.id + '"], a[href="#' + p.id + '"]');
                if (trigger) try { window.bootstrap.Tab.getOrCreateInstance(trigger).show(); } catch (e) { /* nada */ }
            }
        }
    }
    function tip(text) {
        if (!text) return;
        var old = document.querySelector('.sami-guide-tip');
        if (old) old.remove();
        var t = document.createElement('div');
        t.className = 'sami-guide-tip';
        t.setAttribute('role', 'status');
        t.innerHTML = '<i class="fas fa-hand-pointer me-2" aria-hidden="true"></i>';
        t.appendChild(document.createTextNode(text));
        document.body.appendChild(t);
        setTimeout(function () { t.remove(); }, 7000);
    }
    function empty(el) {
        if (el.disabled || el.type === 'hidden' || el.type === 'submit' || el.type === 'button') return false;
        if (el.type === 'checkbox' || el.type === 'radio') return el.required && !el.checked;
        return !String(el.value || '').trim();
    }
    function autoTarget() {
        // «?guia=auto»: el formulario principal de la pantalla con campos obligatorios vacíos (o el primero que guarda)
        var main = document.querySelector('main') || document.body;
        var forms = Array.prototype.slice.call(main.querySelectorAll('form')).filter(function (f) {
            return (f.method || '').toLowerCase() === 'post' && isVisible(f) && !f.closest('.modal, nav, .navbar, .dropdown-menu');
        });
        var pending = forms.filter(function (f) {
            return Array.prototype.slice.call(f.querySelectorAll('[required]')).some(empty);
        });
        var form = pending[0] || forms.filter(function (f) { return f.querySelector('textarea, select, input:not([type=hidden])'); })[0] || forms[0];
        if (form) { form.setAttribute('data-guide-auto', '1'); return '[data-guide-auto="1"]'; }
        var btn = main.querySelector('.btn-primary, .btn-success');
        if (btn) { btn.setAttribute('data-guide-auto', '1'); return '[data-guide-auto="1"]'; }
        return null;
    }
    function highlight(selector, hint) {
        addStyle();
        if (selector === 'auto') selector = autoTarget();
        var found = query(selector);
        if (!found.length) return false;
        found.forEach(openParents);
        var shown = found.filter(isVisible);
        if (!shown.length) return false;
        document.querySelectorAll('.sami-guide-glow, .sami-guide-field').forEach(function (el) {
            el.classList.remove('sami-guide-glow', 'sami-guide-field');
        });
        var fields = [];
        shown.forEach(function (el) {
            el.classList.add('sami-guide-glow');
            var inner = /^(INPUT|SELECT|TEXTAREA)$/.test(el.tagName) ? [el] :
                Array.prototype.slice.call(el.querySelectorAll('input:not([type=hidden]), select, textarea, button[type=submit], button:not([type])'));
            inner.forEach(function (f) { if (isVisible(f)) { f.classList.add('sami-guide-field'); fields.push(f); } });
        });
        shown[0].scrollIntoView({behavior: 'smooth', block: 'center'});
        var first = fields.filter(function (f) { return /^(INPUT|SELECT|TEXTAREA)$/.test(f.tagName) && empty(f); })[0];
        setTimeout(function () { try { (first || fields[0] || shown[0]).focus({preventScroll: true}); } catch (e) { /* nada */ } }, 450);
        setTimeout(function () {
            shown.forEach(function (el) { el.classList.remove('sami-guide-glow'); });
            fields.forEach(function (f) { f.classList.remove('sami-guide-field'); });
        }, 9000);
        tip(hint || (first ? 'Llena los campos iluminados y guarda.' : 'Aquí se completa el paso pendiente.'));
        return true;
    }
    function goGuide(node) {
        var here = node.getAttribute('data-guide-here'), go = node.getAttribute('data-guide-go'), hint = node.getAttribute('data-guide-hint');
        if (here && highlight(here, hint)) {
            // si lo iluminado es un enlace a la página donde se llena, que llegue con los campos iluminados
            if (go) query(here).forEach(function (el) { if (el.tagName === 'A') el.href = go; });
            return;
        }
        if (go) { window.location.href = go; return; }
        tip((hint ? hint + ' ' : '') + 'Este paso lo completa otra persona o se hace desde otra pantalla.');
    }
    function goSource(node) {
        var src = node.getAttribute('data-source');
        if (!src) return;
        if (src.charAt(0) === '#') {
            var target = document.querySelector(src);
            if (target) { if (target.tagName === 'DETAILS') target.open = true; highlight(src, 'Aquí está quién lo hizo, cuándo y con qué comentario.'); }
            return;
        }
        window.location.href = src;
    }
    function currentNode(from) {
        var scope = (from && from.closest('.sami-flow')) || document;
        return scope.querySelector('.sami-node.current[data-guide-here], .sami-node.current[data-guide-go]') ||
            document.querySelector('.sami-node.current[data-guide-here], .sami-node.current[data-guide-go], .sami-node.parallel[data-guide-here]');
    }
    function activate(el) {
        if (el.hasAttribute('data-guide-current')) {
            var node = currentNode(el);
            if (node) { node.scrollIntoView({behavior: 'smooth', block: 'center'}); setTimeout(function () { goGuide(node); }, 350); }
            else tip('No hay un paso pendiente que se complete desde esta pantalla.');
            return true;
        }
        if (el.hasAttribute('data-guide-here') || el.hasAttribute('data-guide-go')) { goGuide(el); return true; }
        if (el.hasAttribute('data-source')) { goSource(el); return true; }
        return false;
    }
    document.addEventListener('click', function (e) {
        var el = e.target.closest('[data-guide-current], .sami-node[data-guide-here], .sami-node[data-guide-go], .sami-node[data-source]');
        if (!el || e.target.closest('a[href]:not(.sami-node), input, select, textarea')) return;
        if (activate(el)) e.preventDefault();
    });
    document.addEventListener('keydown', function (e) {
        if (e.key !== 'Enter' && e.key !== ' ') return;
        var el = e.target;
        if (el && el.matches && el.matches('.sami-node, [data-guide-current]') && activate(el)) e.preventDefault();
    });
    function fromUrl() {
        var m = /[?&]guia=([^&#]*)/.exec(window.location.search);
        var sel;
        if (m) {
            sel = decodeURIComponent(m[1].replace(/\+/g, ' '));
        } else if (/^#[A-Za-z][\w-]*$/.test(window.location.hash || '')) {
            // enlaces «…#decision» / «…#finalizar»: el diagrama de arriba se dibuja después y movía la página;
            // sólo se guía si lo marcado es una zona para completar (tarjeta, formulario o botón)
            var target = document.querySelector(window.location.hash);
            if (!target || !target.matches('form, .card, button, [data-guide-zone]')) return;
            sel = window.location.hash;
        } else {
            return;
        }
        var tries = 0;
        function settle() {                           // al cargar, lo que se dibuja después (diagrama, tablas) mueve la
            var userMoved = false;                    // página e interrumpe el desplazamiento: si la zona quedó fuera de
            function stop() { userMoved = true; }     // vista se vuelve a llevar, salvo que la persona ya se movió sola
            ['wheel', 'touchstart', 'keydown', 'mousedown'].forEach(function (ev) {
                window.addEventListener(ev, stop, {once: true, passive: true});
            });
            [700, 1600, 2800].forEach(function (ms) {
                setTimeout(function () {
                    if (userMoved) return;
                    var el = query(sel).filter(isVisible)[0];
                    if (!el) return;
                    var r = el.getBoundingClientRect();
                    if (r.bottom < 0 || r.top > window.innerHeight) el.scrollIntoView({block: 'center'});
                }, ms);
            });
        }
        function attempt() {                          // los formularios dinámicos pueden tardar un momento
            if (highlight(sel)) { settle(); return; }
            if (++tries <= 10) setTimeout(attempt, 250);
        }
        if (document.readyState === 'complete') attempt(); else window.addEventListener('load', attempt);
    }
    window.SAMI_GUIDE = {highlight: highlight, current: function () { var n = currentNode(); if (n) goGuide(n); }};
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', fromUrl); else fromUrl();
})();
