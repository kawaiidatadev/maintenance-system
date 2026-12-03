/* Ayuda al capturar: mismo formato y mismas reglas que el servidor (app/core/data_quality.py). */
(function () {
    'use strict';
    var main = document.querySelector('.sami-main');
    if (!main) return;
    function json(id) { var el = document.getElementById(id); try { return el ? JSON.parse(el.textContent) : null; } catch (e) { return null; } }
    var cfg = json('sami-form-rules') || {fields: {}}, restore = json('sami-form-restore');
    var rules = cfg.fields || {};

    // ---------- formato ----------
    var LONG = /^(description|notes|comments?|instructions|problem_description|root_cause|work_performed|parts_used|resolution(_summary)?|closure_notes|general_notes|symptoms?|narrative|cause|solution|steps|release_steps|energy_sources|required_ppe|reason|initial_comment)$|_(notes|comment|description)$/;
    var CODE = /^(code|serial_number|barcode|supplier_part_number|system_code)$/;
    function clean(v, multi) {
        v = (v || '').normalize('NFC').replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f\u200b-\u200f\u2028\u2029\u2060\ufeff]/g, '');
        if (multi) return v.replace(/\r\n?/g, '\n').split('\n').map(function (l) { return l.replace(/[ \t\u00a0]+/g, ' ').replace(/\s+$/, ''); }).join('\n').replace(/\n{3,}/g, '\n\n').trim();
        return v.replace(/[\s\u00a0]+/g, ' ').trim();
    }
    function fmtCode(v) { return clean(v).toUpperCase().replace(/\s*-\s*/g, '-').replace(/\s+/g, '-').replace(/-{2,}/g, '-').replace(/^-|-$/g, ''); }
    function fmtPhone(v) {
        v = clean(v); var ext = '', m = v.match(/\s*(?:ext\.?|extensi[oó]n|x)\s*(\d{1,6})\s*$/i);
        if (m) { ext = ' ext. ' + m[1]; v = v.slice(0, m.index); }
        var d = v.replace(/\D/g, '');
        if (d.length === 10 && v.trim()[0] !== '+') return d.slice(0, 3) + ' ' + d.slice(3, 6) + ' ' + d.slice(6) + ext;
        if (d.length === 12 && d.indexOf('52') === 0) return '+52 ' + d.slice(2, 5) + ' ' + d.slice(5, 8) + ' ' + d.slice(8) + ext;
        return v.trim() + ext;
    }
    function fold(s) { return (s || '').normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/\s+/g, ' ').trim(); }
    function format(el) {
        var n = el.name, v = el.value, out = v;
        if (!n || el.type === 'password' || el.type === 'file' || el.type === 'hidden' || /csrf|password|phrase|confirm_username|technical_data/.test(n)) return;
        if (el.tagName === 'TEXTAREA' || LONG.test(n) || v.indexOf('\n') >= 0) out = clean(v, true);
        else if (CODE.test(n) && !cfg.noCode) out = v.trim() ? fmtCode(v) : '';
        else if (el.type === 'email' || /(^|_)email$/.test(n)) out = clean(v).toLowerCase();
        else if (/^(phone|mobile_phone)$/.test(n)) out = v.trim() ? fmtPhone(v) : '';
        else if (el.type === 'text' || el.type === 'search' || !el.type) {
            out = clean(v);
            var opts = rules[n] && rules[n].options;
            if (opts && out) { var f = fold(out); for (var i = 0; i < opts.length; i++) if (fold(opts[i]) === f) { out = opts[i]; break; } }
        }
        if (out !== v) {
            el.value = out;
            if (clean(v, el.tagName === 'TEXTAREA') !== out) note(el, 'Formato ajustado: «' + v.trim().slice(0, 30) + '» → «' + out.slice(0, 30) + '»');
        }
    }
    function holder(el) { return el.closest('.input-group') || el; }
    function note(el, text, bad) {
        var box = holder(el), id = (el.id || el.name) + '-qn', n = document.getElementById(id);
        if (!text) { if (n) n.remove(); return; }
        if (!n) { n = document.createElement('div'); n.id = id; n.className = 'small mt-1 sami-qn'; box.insertAdjacentElement('afterend', n); }
        n.className = 'small mt-1 sami-qn ' + (bad ? 'text-danger' : 'text-success');
        n.textContent = text;
    }

    // ---------- reglas ----------
    function field(form, name) { return form.querySelector('[name="' + CSS.escape(name) + '"]'); }
    function applies(form, r) { if (!r.when) return true; var w = field(form, r.when[0]); return !w || w.value === r.when[1]; }
    function check(form, el) {
        var r = rules[el.name]; if (!r || el.disabled) return '';
        if (!applies(form, r)) { el.setCustomValidity(''); return ''; }
        var v = (el.value || '').trim(), msg = '';
        if (!v) msg = r.required ? 'Este dato es obligatorio.' : '';
        else if (r.maxlen && v.length > r.maxlen) msg = 'Hasta ' + r.maxlen + ' caracteres (llevas ' + v.length + ').';
        else if (r.kind === 'int' || r.kind === 'number') {
            var x = Number(v.replace(/,/g, ''));
            if (isNaN(x) || (r.kind === 'int' && !Number.isInteger(x))) msg = 'Escribe un número' + (r.kind === 'int' ? ' entero.' : '.');
            else if (r.min !== undefined && x < r.min) msg = 'No puede ser menor que ' + r.min + '.';
            else if (r.max !== undefined && x > r.max) msg = 'No puede ser mayor que ' + r.max + '.';
            else ['gte', 'lte'].forEach(function (op) {
                var o = r[op] && field(form, r[op]); if (!o || o.value === '' || msg) return;
                var y = Number(String(o.value).replace(/,/g, '')), lbl = (rules[r[op]] || {}).label || r[op];
                if (op === 'gte' && x < y) msg = 'No puede ser menor que «' + lbl + '».';
                if (op === 'lte' && x > y) msg = 'No puede ser mayor que «' + lbl + '».';
            });
        } else if (r.kind === 'date' && r.notBefore) {
            var o2 = field(form, r.notBefore);
            if (o2 && o2.value && v < o2.value) msg = 'No puede ser anterior a «' + ((rules[r.notBefore] || {}).label || r.notBefore) + '».';
        } else if (r.kind === 'email' && !/^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$/.test(v)) msg = 'No parece un correo válido.';
        else if (r.kind === 'url' && !/^https?:\/\/\S+\.\S+/.test(v)) msg = 'Debe empezar con http:// o https://';
        if (!msg && el.dataset.taken === v) msg = 'Ya existe un registro con este valor.';
        el.setCustomValidity(msg);
        el.classList.toggle('is-invalid', !!msg);
        note(el, msg, true);
        return msg;
    }
    function prepare(form) {
        Object.keys(rules).forEach(function (name) {
            var r = rules[name], el = field(form, name);
            if (!el || el.type === 'hidden') return;
            if (r.required && applies(form, r)) {
                el.required = true;
                var lbl = el.id && form.querySelector('label[for="' + CSS.escape(el.id) + '"]');
                if (lbl && !/\*\s*$/.test(lbl.textContent) && !lbl.querySelector('.req')) lbl.insertAdjacentHTML('beforeend', ' <span class="req text-danger" title="Obligatorio">*</span>');
            }
            if (r.maxlen && el.tagName !== 'SELECT') el.maxLength = r.maxlen;
            if (r.kind === 'int' || r.kind === 'number') {
                if (r.min !== undefined) el.min = r.min;
                if (r.max !== undefined) el.max = r.max;
                el.inputMode = r.kind === 'int' ? 'numeric' : 'decimal';
            }
            if (r.options && r.options.length && el.tagName === 'INPUT' && !el.getAttribute('list')) {
                var dl = document.createElement('datalist'); dl.id = 'dl-' + name;
                r.options.forEach(function (o) { var op = document.createElement('option'); op.value = o; dl.appendChild(op); });
                form.appendChild(dl); el.setAttribute('list', dl.id); el.autocomplete = 'off';
            }
            if (r.hint && !el.dataset.help) note(el, '');
            if (r.unique) {
                el.addEventListener('change', function () {
                    var v = el.value.trim(); if (!v) return;
                    var m = location.pathname.match(/\/(\d+)(?:\/|$)/);
                    fetch('/api/unique-check?' + new URLSearchParams({endpoint: r.unique, field: name, value: v, exclude: m ? m[1] : ''}))
                        .then(function (res) { return res.json(); }).then(function (d) { el.dataset.taken = d.taken ? v : ''; check(form, el); })
                        .catch(function () {});
                });
            }
        });
        form.addEventListener('focusout', function (e) {
            var el = e.target; if (!el.name || !/^(INPUT|TEXTAREA)$/.test(el.tagName)) return;
            format(el); check(form, el);
        });
        form.addEventListener('change', function (e) { Object.keys(rules).forEach(function (n) { var o = field(form, n); if (o && o !== e.target && o.value) check(form, o); }); });
        form.addEventListener('submit', function (e) {
            if (e.submitter && e.submitter.formNoValidate) return;
            form.querySelectorAll('input, textarea').forEach(format);
            var first = null;
            Object.keys(rules).forEach(function (n) { var el = field(form, n); if (el && check(form, el) && !first) first = el; });
            if (first) {
                e.preventDefault(); e.stopImmediatePropagation();
                first.scrollIntoView({behavior: 'smooth', block: 'center'}); first.focus({preventScroll: true});
                form.querySelectorAll('[data-submitting]').forEach(function (b) { b.removeAttribute('data-submitting'); });
                form.removeAttribute('data-submitting');
            }
        }, true);
    }

    var forms = Array.prototype.filter.call(main.querySelectorAll('form'), function (f) {
        var action = f.getAttribute('action');
        return (f.method || '').toLowerCase() === 'post' && (!action || new URL(action, location.href).pathname === location.pathname);
    });
    forms.forEach(prepare);
    // Lo que no se guardó por un error vuelve a su lugar
    if (restore && forms.length) {
        var target = forms.find(function (f) { return Object.keys(restore).some(function (n) { return field(f, n); }); }) || forms[0];
        Object.keys(restore).forEach(function (n) {
            var el = field(target, n); if (!el || el.type === 'file' || el.type === 'password') return;
            if (el.type === 'checkbox' || el.type === 'radio') {
                target.querySelectorAll('[name="' + CSS.escape(n) + '"]').forEach(function (o) { o.checked = o.value === restore[n] || (o.type === 'checkbox' && !!restore[n] && o.value === 'on'); });
            } else { el.value = restore[n]; el.dispatchEvent(new Event('change', {bubbles: true})); }
        });
        Object.keys(rules).forEach(function (n) { var el = field(target, n); if (el) check(target, el); });
    }
    // Fuera de las reglas, cualquier formulario recibe al menos la limpieza de espacios al salir de cada campo
    Array.prototype.forEach.call(main.querySelectorAll('form'), function (f) {
        if (forms.indexOf(f) >= 0) return;
        f.addEventListener('focusout', function (e) { var el = e.target; if (el.name && /^(INPUT|TEXTAREA)$/.test(el.tagName)) format(el); });
    });
})();
