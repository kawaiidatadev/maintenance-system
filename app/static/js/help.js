/* Ayuda en pantalla: descripción bajo cada campo y explicación de términos. */
(function () {
    'use strict';
    var src = document.getElementById('sami-help');
    if (!src) return;
    var data = JSON.parse(src.textContent), main = document.querySelector('.sami-main');
    if (!main) return;
    var exact = {}, patterns = [];
    Object.keys(data.fields).forEach(function (k) {
        if (k.indexOf('*') < 0) exact[k] = data.fields[k];
        else patterns.push([k.length, new RegExp('^' + k.replace(/[.+?^${}()|[\]\\]/g, '\\$&').replace(/\*/g, '.*') + '$'), data.fields[k]]);
    });
    patterns.sort(function (a, b) { return b[0] - a[0]; });
    function text(name) {
        if (exact[name]) return exact[name];
        for (var i = 0; i < patterns.length; i++) if (patterns[i][1].test(name)) return patterns[i][2];
        return null;
    }
    var seq = 0;
    function shown(el) { return el.offsetParent !== null || el.closest('.collapse, .modal, details, .tab-pane, [style*="display"]'); }
    function annotate(el) {
        if (el.dataset.help || /^(hidden|submit|button|reset|image)$/.test(el.type || '') || !el.name) return;
        var t = text(el.name.replace('[]', ''));
        if (!t) return;
        el.dataset.help = '1';
        if (!el.title) el.title = t;
        var group = el.closest('.btn-group, .db-legend'), table = el.closest('table, .select2-container');
        var multi = /^(radio|checkbox)$/.test(el.type);
        if (multi && el.form && el.form.querySelector('[data-help-for="' + CSS.escape(el.name) + '"]')) return;
        if (table || group || el.closest('.sami-sidebar, .md-toolbar, .pal, .dropdown-menu, .navbar, header, [role="search"]')) return;      // ahí basta la ayuda al pasar el cursor
        var box = el.closest('.form-check, .input-group') || el;
        var next = box.nextElementSibling;
        while (next && (next.matches('.select2, .invalid-feedback, datalist') || next.tagName === 'LABEL' && multi)) { box = next; next = next.nextElementSibling; }
        var parentHasHelp = next && next.matches('.form-text, small');
        var id = 'fh-' + (++seq);
        if (parentHasHelp) { if (!next.id) next.id = id; el.setAttribute('aria-describedby', next.id); return; }
        var d = document.createElement('div');
        d.className = 'form-text fh' + (box.matches('.d-flex > *') ? ' fh-inline' : '');
        d.id = id; d.textContent = t; d.setAttribute('data-help-for', el.name);
        // En barras de una sola línea (filtros) se muestra sólo como ayuda emergente
        var row = box.parentElement, check = el.closest('.form-check');
        if (multi && check) check.appendChild(d);
        else {
            var cs = row ? getComputedStyle(row) : null;
            if (cs && cs.display.indexOf('flex') >= 0 && cs.flexDirection.indexOf('row') === 0) return;
            box.insertAdjacentElement('afterend', d);
        }
        el.setAttribute('aria-describedby', id);
    }
    function scan(root) { root.querySelectorAll('input[name], select[name], textarea[name]').forEach(annotate); }
    scan(document);
    // Términos del glosario en encabezados de tabla, insignias e indicadores
    var terms = {};
    Object.keys(data.glossary).forEach(function (k) { terms[k.toLowerCase()] = data.glossary[k]; });
    main.querySelectorAll('th, .badge, dt, .form-label, .db-kpi .small:first-child, .db-bars span:first-child').forEach(function (n) {
        if (n.title || n.querySelector('input, select')) return;
        var s = n.textContent.trim().toLowerCase(), hit = terms[s] || terms[s.split(/ [·(:]| – /)[0]];
        if (hit) { n.title = hit; n.classList.add('has-term'); }
    });
    new MutationObserver(function (list) {
        list.forEach(function (m) { m.addedNodes.forEach(function (n) { if (n.nodeType === 1 && !n.classList.contains('fh')) scan(n); }); });
    }).observe(main, {childList: true, subtree: true});
    // Mostrar u ocultar las explicaciones (preferencia de cada persona)
    var btn = document.getElementById('samiHelpToggle');
    function apply(on) {
        document.documentElement.classList.toggle('help-off', !on);
        if (btn) { btn.setAttribute('aria-pressed', on); btn.title = on ? 'Ocultar explicaciones' : 'Mostrar explicaciones'; }
    }
    var on = true;
    try { on = localStorage.getItem('sami.help') !== 'off'; } catch (e) {}
    apply(on);
    if (btn) btn.addEventListener('click', function () { on = !on; apply(on); try { localStorage.setItem('sami.help', on ? 'on' : 'off'); } catch (e) {} });
})();
