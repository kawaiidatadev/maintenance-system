/* Código único del registro (macro _code_field.html).
   Automático: SAMI lo genera y lo actualiza si cambian los datos de los que depende (p. ej. tipo de equipo).
   «Escribir mi código»: el campo se abre y se revisa en vivo que nadie más lo use. */
(function () {
    'use strict';
    var AUTO = 'Se generó solo y no se repite. Puedes seguir con el registro o escribir uno propio.';
    var KEEP = 'Código actual. Usa «Cambiar código» sólo si de verdad necesitas otro.';
    var MANUAL = 'Escribe tu código; SAMI revisa que nadie más lo use.';

    function getJSON(url) {
        return fetch(url, {headers: {'X-Requested-With': 'fetch', 'Accept': 'application/json'}, credentials: 'same-origin'})
            .then(function (r) { if (!r.ok) { throw new Error(r.status); } return r.json(); });
    }

    function init(box) {
        if (box.dataset.codeReady) { return; }
        box.dataset.codeReady = '1';
        var input = box.querySelector('[data-code-input]');
        var mode = box.querySelector('[data-code-mode]');
        var btn = box.querySelector('[data-code-toggle]');
        var msg = document.getElementById(box.dataset.msg);
        var form = box.closest('form');
        var edit = box.dataset.edit === '1';
        var original = box.dataset.original || '';
        var lastAuto = edit ? '' : input.value;
        var timer = null, seq = 0;
        box.dataset.ok = '1';

        function say(text, kind) {
            if (!msg) { return; }
            msg.textContent = text;
            msg.classList.remove('text-success', 'text-danger');
            if (kind) { msg.classList.add(kind); }
        }
        function depValue(name) {
            var scope = form || document;
            var el = scope.querySelector('[name="' + name + '"]') || document.getElementById(name);
            return el ? el.value : '';
        }
        function refresh() {
            if (mode.value !== 'auto') { return; }
            var params = new URLSearchParams();
            (box.dataset.deps || '').split(',').filter(Boolean).forEach(function (d) { params.set(d, depValue(d)); });
            var mine = ++seq;
            getJSON(box.dataset.next + '?' + params.toString()).then(function (d) {
                if (mine !== seq || mode.value !== 'auto' || !d.code) { return; }
                input.value = d.code; lastAuto = d.code;
                input.dispatchEvent(new Event('change', {bubbles: true}));
            }).catch(function () { /* se queda el que ya tenía; al guardar se asigna uno libre */ });
        }
        function check() {
            var v = input.value.trim();
            if (!v) {
                box.dataset.ok = '0';
                input.classList.remove('is-valid'); input.classList.add('is-invalid');
                say('Escribe un código o vuelve al automático.', 'text-danger');
                return;
            }
            if (edit && v.toLowerCase() === original.toLowerCase()) {
                box.dataset.ok = '1'; input.classList.remove('is-valid', 'is-invalid');
                say('Es el código actual.'); return;
            }
            var mine = ++seq;
            getJSON(box.dataset.check + '?code=' + encodeURIComponent(v) + '&excluir=' + encodeURIComponent(box.dataset.exclude || ''))
                .then(function (d) {
                    if (mine !== seq || mode.value !== 'manual') { return; }
                    box.dataset.ok = d.ok ? '1' : '0';
                    input.classList.toggle('is-valid', !!d.ok); input.classList.toggle('is-invalid', !d.ok);
                    say(d.message, d.ok ? 'text-success' : 'text-danger');
                }).catch(function () { box.dataset.ok = '1'; say('No se pudo revisar ahora; se revisará al guardar.'); });
        }
        function label(manual) {
            btn.innerHTML = manual
                ? '<i class="fas fa-rotate-left me-1" aria-hidden="true"></i>' + (edit ? 'Dejar el actual' : 'Usar el automático')
                : '<i class="fas fa-pen me-1" aria-hidden="true"></i>' + (edit ? 'Cambiar código' : 'Escribir mi código');
            btn.setAttribute('aria-pressed', manual ? 'true' : 'false');
        }
        function setMode(m, quiet) {
            mode.value = m;
            var manual = m === 'manual';
            input.readOnly = !manual;
            input.classList.remove('is-valid', 'is-invalid');
            box.dataset.ok = '1';
            box.dataset.mode = m;
            label(manual);
            if (manual) {
                say(MANUAL);
                if (!quiet) { input.focus(); input.select(); }
            } else if (edit) {
                input.value = original; say(KEEP);
            } else {
                if (lastAuto) { input.value = lastAuto; }
                say(AUTO); refresh();
            }
        }

        btn.addEventListener('click', function () {
            setMode(mode.value === 'manual' ? (edit ? 'keep' : 'auto') : 'manual');
        });
        input.addEventListener('input', function () {
            if (mode.value !== 'manual') { return; }
            clearTimeout(timer); timer = setTimeout(check, 300);
        });
        (box.dataset.deps || '').split(',').filter(Boolean).forEach(function (d) {
            var scope = form || document;
            var el = scope.querySelector('[name="' + d + '"]') || document.getElementById(d);
            if (el) {
                el.addEventListener('change', refresh);
                el.addEventListener('input', function () { clearTimeout(timer); timer = setTimeout(refresh, 400); });
            }
        });
        if (form) {
            form.addEventListener('submit', function (ev) {
                if (mode.value === 'manual' && box.dataset.ok === '0') {
                    ev.preventDefault(); ev.stopImmediatePropagation();
                    input.focus();
                    say((msg && msg.textContent) || 'Revisa el código.', 'text-danger');
                }
            }, true);
        }
        box._code = {
            saved: function (code, id) {   // formularios que guardan solos (modo sencillo)
                edit = true; original = code || input.value; box.dataset.edit = '1';
                if (id) { box.dataset.exclude = id; }
                if (mode.value === 'manual') { input.value = original; label(true); return; }
                input.value = original; setMode('keep', true);
            },
            reset: function () {
                edit = false; original = ''; lastAuto = ''; box.dataset.edit = '0'; box.dataset.exclude = '';
                input.value = ''; setMode('auto', true);
            }
        };
        if (mode.value === 'manual') { setMode('manual', true); check(); }
        else if (!edit && (box.dataset.deps || '')) { refresh(); }
    }

    function scan(root) { (root || document).querySelectorAll('[data-code-field]').forEach(init); }
    if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', function () { scan(); }); } else { scan(); }
    function api(box, name) { var b = box && box.closest ? (box.matches('[data-code-field]') ? box : box.querySelector('[data-code-field]')) : null; return b && b._code ? b._code[name] : function () {}; }
    window.SAMICodeField = {
        scan: scan, init: init,
        saved: function (scope, code, id) { api(scope, 'saved')(code, id); },
        reset: function (scope) { api(scope, 'reset')(); }
    };
})();
