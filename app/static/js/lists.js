/* Listados: buscar, ordenar, paginar, elegir columnas y exportar, en cualquier tabla de datos. */
(function () {
    'use strict';
    var main = document.querySelector('.sami-main');
    if (!main) return;
    var STORE = 'sami.list.' + location.pathname;
    function load() { try { return JSON.parse(localStorage.getItem(STORE) || '{}'); } catch (e) { return {}; } }
    function save(state) { try { localStorage.setItem(STORE, JSON.stringify(state)); } catch (e) {} }
    function text(cell) { return (cell ? cell.innerText || cell.textContent : '').replace(/\s+/g, ' ').trim(); }
    function key(v) {
        var d = v.match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})(?:\s+(\d{1,2}):(\d{2}))?/);
        if (d) return [1, Date.UTC(+d[3], +d[2] - 1, +d[1], +(d[4] || 0), +(d[5] || 0))];
        var iso = v.match(/^\d{4}-\d{2}-\d{2}/);
        if (iso) return [1, Date.parse(v.replace(' ', 'T')) || 0];
        var num = v.replace(/[$€£%\s]|MXN|USD|EUR/g, '').replace(/,(?=\d{3}(\D|$))/g, '');
        if (/^-?\d+(\.\d+)?$/.test(num)) return [1, parseFloat(num)];
        return [0, v.toLocaleLowerCase('es')];
    }
    function eligible(table) {
        if (table.dataset.list === 'off' || table.classList.contains('dataTable') || table.closest('.dataTables_wrapper, .modal, .dropdown-menu, .sami-sidebar')) return false;
        var head = table.tHead, body = table.tBodies[0];
        if (!head || !body || head.rows.length !== 1) return false;
        var rows = body.rows;
        if (table.dataset.list === 'on') return rows.length > 0;
        if (rows.length < 8) return false;
        if (body.querySelector('input:not([type=hidden]), select, textarea, [rowspan], [colspan]')) return false;   // tablas de captura
        return true;
    }

    function enhance(table, index) {
        var body = table.tBodies[0], headers = Array.prototype.slice.call(table.tHead.rows[0].cells);
        var all = Array.prototype.slice.call(body.rows).filter(function (r) { return !r.classList.contains('collapse'); });
        var details = new Map();
        all.forEach(function (r) { var n = r.nextElementSibling; if (n && n.classList.contains('collapse')) details.set(r, n); });
        var state = load()[index] || {}, page = 0;
        state.size = state.size || 25;
        state.hidden = state.hidden || [];
        var bar = document.createElement('div');
        bar.className = 'sami-listbar d-flex flex-wrap gap-2 align-items-center mb-2';
        bar.innerHTML = '<div class="position-relative flex-grow-1" style="max-width:340px"><i class="fas fa-search position-absolute" style="left:.7rem;top:.62rem;font-size:.8rem;opacity:.6"></i>' +
            '<input type="search" class="form-control form-control-sm ps-4" placeholder="Buscar en la tabla" aria-label="Buscar en la tabla"></div>' +
            '<select class="form-select form-select-sm" style="width:auto" aria-label="Renglones por página"><option value="25">25</option><option value="50">50</option><option value="100">100</option><option value="0">Todos</option></select>' +
            '<div class="dropdown"><button class="btn btn-sm btn-outline-secondary dropdown-toggle" type="button" data-bs-toggle="dropdown" data-bs-auto-close="outside"><i class="fas fa-table-columns me-1"></i>Columnas</button><div class="dropdown-menu p-2 small"></div></div>' +
            '<button type="button" class="btn btn-sm btn-outline-secondary" title="Descargar lo que se ve en Excel (CSV)"><i class="fas fa-file-csv me-1"></i>Exportar</button>' +
            '<span class="small text-muted ms-auto sami-count"></span>';
        var wrap = table.closest('.card') && table.closest('.card').parentNode === table.closest('.card').parentNode ? table.closest('.card') : (table.closest('.table-responsive') || table);
        wrap.parentNode.insertBefore(bar, wrap);
        var pager = document.createElement('nav');
        pager.className = 'sami-pager d-flex justify-content-end gap-1 mt-2';
        wrap.parentNode.insertBefore(pager, wrap.nextSibling);
        var input = bar.querySelector('input'), size = bar.querySelector('select'), menu = bar.querySelector('.dropdown-menu');
        input.value = '';      // la búsqueda no se recuerda: una búsqueda vieja dejaba vacías otras listas de la misma pantalla
        delete state.q;
        size.value = String(state.size);

        headers.forEach(function (th, i) {
            var label = text(th) || ('Columna ' + (i + 1));
            if (th.dataset.sort !== 'off' && label) {
                th.classList.add('sami-sortable'); th.tabIndex = 0; th.setAttribute('aria-sort', 'none'); th.title = 'Ordenar por ' + label;
                var go = function () { state.dir = state.col === i && state.dir === 'asc' ? 'desc' : 'asc'; state.col = i; page = 0; sort(); render(); };
                th.addEventListener('click', go);
                th.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(); } });
            }
            var id = 'col-' + index + '-' + i;
            menu.insertAdjacentHTML('beforeend', '<div class="form-check"><input class="form-check-input" type="checkbox" id="' + id + '" data-col="' + i + '"><label class="form-check-label" for="' + id + '"></label></div>');
            menu.querySelector('label[for="' + id + '"]').textContent = label;
            menu.querySelector('#' + id).checked = state.hidden.indexOf(i) < 0;
        });
        menu.addEventListener('change', function (e) {
            var i = +e.target.dataset.col;
            state.hidden = state.hidden.filter(function (x) { return x !== i; });
            if (!e.target.checked) state.hidden.push(i);
            columns(); persist();
        });
        function columns() {
            table.querySelectorAll('tr').forEach(function (tr) {
                Array.prototype.forEach.call(tr.cells, function (c, i) { c.style.display = state.hidden.indexOf(i) >= 0 ? 'none' : ''; });
            });
        }
        function sort() {
            headers.forEach(function (th, i) { th.setAttribute('aria-sort', i === state.col ? (state.dir === 'asc' ? 'ascending' : 'descending') : 'none'); });
            if (state.col === undefined) return;
            var dir = state.dir === 'desc' ? -1 : 1;
            all.sort(function (a, b) {
                var x = key(text(a.cells[state.col])), y = key(text(b.cells[state.col]));
                if (x[0] !== y[0]) return (y[0] - x[0]) * dir;
                return (x[1] < y[1] ? -1 : x[1] > y[1] ? 1 : 0) * dir;
            });
            all.forEach(function (r) { body.appendChild(r); if (details.has(r)) body.appendChild(details.get(r)); });
        }
        function visible() {
            var q = input.value.trim().toLocaleLowerCase('es').normalize('NFKD').replace(/[̀-ͯ]/g, '');
            if (!q) return all;
            var words = q.split(/\s+/);
            return all.filter(function (r) {
                var t = text(r).toLocaleLowerCase('es').normalize('NFKD').replace(/[̀-ͯ]/g, '');
                return words.every(function (w) { return t.indexOf(w) >= 0; });
            });
        }
        function render() {
            var rows = visible(), n = +size.value, pages = n ? Math.max(1, Math.ceil(rows.length / n)) : 1;
            page = Math.min(page, pages - 1);
            var start = n ? page * n : 0, end = n ? start + n : rows.length;
            all.forEach(function (r) { r.style.display = 'none'; if (details.has(r)) details.get(r).classList.remove('show'); });
            rows.slice(start, end).forEach(function (r) { r.style.display = ''; });
            bar.querySelector('.sami-count').textContent = rows.length ? 'Mostrando ' + (start + 1) + '–' + Math.min(end, rows.length) + ' de ' + rows.length + (rows.length !== all.length ? ' (de ' + all.length + ')' : '') : (input.value ? 'Ninguna fila contiene «' + input.value + '» (hay ' + all.length + ')' : 'Sin renglones');
            if (state.hidden.length) bar.querySelector('.sami-count').textContent += ' · ' + state.hidden.length + ' columna(s) oculta(s)';
            pager.innerHTML = '';
            if (pages > 1) {
                var add = function (label, p, active, disabled) {
                    var b = document.createElement('button'); b.type = 'button'; b.className = 'btn btn-sm ' + (active ? 'btn-primary' : 'btn-outline-secondary');
                    b.textContent = label; b.disabled = disabled; b.addEventListener('click', function () { page = p; render(); table.scrollIntoView({block: 'nearest'}); }); pager.appendChild(b);
                };
                add('‹', page - 1, false, page === 0);
                for (var p = Math.max(0, page - 2); p < Math.min(pages, page + 3); p++) add(String(p + 1), p, p === page, false);
                add('›', page + 1, false, page >= pages - 1);
            }
            persist();
        }
        function persist() { var all2 = load(); state.size = +size.value; delete state.q; all2[index] = state; save(all2); }
        input.addEventListener('input', function () { page = 0; render(); });
        size.addEventListener('change', function () { page = 0; render(); });
        bar.querySelector('button[title^="Descargar"]').addEventListener('click', function () {
            var cols = headers.map(function (_, i) { return i; }).filter(function (i) { return state.hidden.indexOf(i) < 0 && headers[i].dataset.sort !== 'off'; });
            var esc = function (v) { return '"' + v.replace(/"/g, '""') + '"'; };
            var lines = [cols.map(function (i) { return esc(text(headers[i])); }).join(',')];
            visible().forEach(function (r) { lines.push(cols.map(function (i) { return esc(text(r.cells[i])); }).join(',')); });
            var blob = new Blob(['\ufeff' + lines.join('\r\n')], {type: 'text/csv;charset=utf-8'});
            var a = document.createElement('a'); a.href = URL.createObjectURL(blob);
            a.download = (document.title.split('·')[0].trim() || 'listado').replace(/[^\w\-áéíóúñ ]+/gi, '') + '.csv';
            document.body.appendChild(a); a.click(); setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 500);
        });
        columns(); sort(); render();
    }
    Array.prototype.forEach.call(main.querySelectorAll('table'), function (t, i) { if (eligible(t)) enhance(t, i); });
})();
