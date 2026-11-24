/* Diagramas de decisión de SAMI: dibujo automático (capas) + recorrido interactivo. Sin dependencias. */
(function () {
    'use strict';

    var KIND_LABEL = {question: 'Decisión', choice: 'Elección', switch_max: 'Cálculo', set: 'Resultado parcial',
        end: 'Resultado', step: 'Paso'};
    var NODE_W = 214, GAP_X = 34, GAP_Y = 58, PAD = 24;

    function esc(s) {
        return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
            return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c];
        });
    }

    function byId(tree) {
        var m = {};
        tree.nodes.forEach(function (n) { m[n.id] = n; });
        return m;
    }

    /* Recorrido: misma lógica que trees.walk() en el servidor */
    function walk(tree, answers) {
        var nodes = byId(tree), id = tree.start, path = [], labels = [];
        for (var i = 0; i < 200; i++) {
            var n = nodes[id];
            if (!n) break;
            path.push(id);
            if (n.type === 'end') return {path: path, end: id, pending: null, labels: labels};
            if (n.type === 'set' || n.type === 'step') { labels.push([n.text, '']); id = n.next; continue; }
            if (n.type === 'switch_max') {
                var vals = n.of.map(function (k) { return answers[k]; });
                if (vals.some(function (v) { return n.order.indexOf(v) < 0; })) return {path: path, end: null, pending: n.of[0], labels: labels};
                var best = vals.slice().sort(function (a, b) { return n.order.indexOf(a) - n.order.indexOf(b); })[0];
                labels.push([n.text, best]);
                id = n.cases[best];
                continue;
            }
            var a = answers[id];
            if (n.type === 'question') {
                if (a !== 'yes' && a !== 'no') return {path: path, end: null, pending: id, labels: labels};
                labels.push([n.text, a === 'yes' ? 'Sí' : 'No']);
                id = n[a];
                continue;
            }
            if (n.type === 'choice') {
                var opt = n.options.filter(function (o) { return o.value === a; })[0];
                if (!opt) return {path: path, end: null, pending: id, labels: labels};
                labels.push([n.text, opt.label]);
                id = opt.next;
                continue;
            }
            break;
        }
        return {path: path, end: null, pending: id, labels: labels};
    }

    /* Capas: camino más largo desde el inicio ignorando aristas de retorno (ciclos) */
    function layout(tree) {
        var nodes = byId(tree), out = {}, back = {};
        tree.edges.forEach(function (e) { (out[e[0]] = out[e[0]] || []).push(e[1]); });
        var state = {}, order = [];
        (function dfs(u) {
            state[u] = 1;
            (out[u] || []).forEach(function (v) {
                if (state[v] === 1) back[u + '>' + v] = true;
                else if (!state[v]) dfs(v);
            });
            state[u] = 2;
            order.push(u);
        })(tree.start);
        order.reverse();
        tree.nodes.forEach(function (n) { if (!state[n.id]) order.push(n.id); });
        var level = {};
        order.forEach(function (u) { if (level[u] == null) level[u] = 0; });
        order.forEach(function (u) {
            (out[u] || []).forEach(function (v) {
                if (back[u + '>' + v]) return;
                level[v] = Math.max(level[v] || 0, level[u] + 1);
            });
        });
        var rows = [];
        order.forEach(function (u) { (rows[level[u]] = rows[level[u]] || []).push(u); });
        rows = rows.filter(Boolean);
        // Orden dentro de cada fila por baricentro de los padres
        var pos = {};
        rows.forEach(function (row, r) {
            if (r > 0) {
                row.sort(function (a, b) { return bary(a) - bary(b); });
            }
            row.forEach(function (u, i) { pos[u] = i - (row.length - 1) / 2; });
        });
        function bary(u) {
            var ps = tree.edges.filter(function (e) { return e[1] === u && pos[e[0]] != null && !back[e[0] + '>' + u]; });
            if (!ps.length) return 0;
            return ps.reduce(function (s, e) { return s + pos[e[0]]; }, 0) / ps.length;
        }
        return {rows: rows, back: back, nodes: nodes};
    }

    function nodeHtml(n) {
        var cls = 'md-node t-' + n.type + (n.tone ? ' tone-' + n.tone : '');
        var title = n.type === 'end' ? n.title : n.text;
        var detail = n.type === 'end' ? n.text : (n.detail || '');
        var who = n.who ? '<span><i class="fas fa-user"></i> ' + esc(n.who) + '</span>' : '';
        return '<div class="' + cls + '" data-id="' + esc(n.id) + '" title="' + esc((n.help || detail || '').slice(0, 400)) + '">' +
            '<div class="md-kind"><span>' + esc(KIND_LABEL[n.type] || n.type) + '</span>' + who + '</div>' +
            '<div class="md-text">' + esc(title) + '</div>' +
            (detail ? '<div class="md-detail">' + esc(detail.length > 150 ? detail.slice(0, 147) + '…' : detail) + '</div>' : '') +
            '</div>';
    }

    function render(container, tree) {
        var lay = layout(tree);
        container.innerHTML = '<div class="md-canvas"><svg></svg></div>';
        var canvas = container.querySelector('.md-canvas'), svg = canvas.querySelector('svg');
        lay.rows.forEach(function (row) {
            row.forEach(function (id) { canvas.insertAdjacentHTML('beforeend', nodeHtml(lay.nodes[id])); });
        });
        var el = {};
        canvas.querySelectorAll('.md-node').forEach(function (d) { el[d.getAttribute('data-id')] = d; });
        var widest = Math.max.apply(null, lay.rows.map(function (r) { return r.length; }));
        var width = Math.max(widest * (NODE_W + GAP_X) + PAD * 2, 320);
        var y = PAD, box = {};
        lay.rows.forEach(function (row) {
            var h = Math.max.apply(null, row.map(function (id) { return el[id].offsetHeight; }));
            var rowW = row.length * NODE_W + (row.length - 1) * GAP_X;
            var x0 = (width - rowW) / 2;
            row.forEach(function (id, i) {
                var x = x0 + i * (NODE_W + GAP_X), hh = el[id].offsetHeight;
                el[id].style.left = x + 'px';
                el[id].style.top = (y + (h - hh) / 2) + 'px';
                box[id] = {x: x, y: y + (h - hh) / 2, w: NODE_W, h: hh};
            });
            y += h + GAP_Y;
        });
        var height = y - GAP_Y + PAD;
        canvas.style.width = width + 'px';
        canvas.style.height = height + 'px';
        svg.setAttribute('width', width);
        svg.setAttribute('height', height);
        var parts = ['<defs><marker id="mdArrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">' +
            '<path d="M0,0 L10,5 L0,10 z" fill="currentColor"></path></marker></defs>'];
        tree.edges.forEach(function (e, i) {
            var a = box[e[0]], b = box[e[1]];
            if (!a || !b) return;
            var isBack = lay.back[e[0] + '>' + e[1]] || b.y <= a.y;
            var d, lx, ly;
            if (isBack) {
                var sx = a.x + a.w, sy = a.y + a.h / 2, tx = b.x + b.w, ty = b.y + b.h / 2, bend = Math.max(sx, tx) + 40;
                d = 'M' + sx + ',' + sy + ' C' + bend + ',' + sy + ' ' + bend + ',' + ty + ' ' + tx + ',' + ty;
                lx = bend - 10; ly = (sy + ty) / 2;
            } else {
                var x1 = a.x + a.w / 2, y1 = a.y + a.h, x2 = b.x + b.w / 2, y2 = b.y, my = (y1 + y2) / 2;
                d = 'M' + x1 + ',' + y1 + ' C' + x1 + ',' + my + ' ' + x2 + ',' + my + ' ' + x2 + ',' + (y2 - 2);
                lx = x1 + (x2 - x1) * 0.25; ly = y1 + (y2 - y1) * 0.32;
            }
            parts.push('<path class="md-edge' + (isBack ? ' back' : '') + '" data-e="' + esc(e[0] + '>' + e[1]) +
                '" d="' + d + '" marker-end="url(#mdArrow)" style="color:currentColor"></path>');
            if (e[2]) {
                var w = Math.min(e[2].length * 6.4 + 10, 150);
                parts.push('<rect class="md-elabel-bg" x="' + (lx - w / 2) + '" y="' + (ly - 9) + '" width="' + w + '" height="16" rx="4"></rect>' +
                    '<text class="md-elabel" x="' + lx + '" y="' + (ly + 3) + '" text-anchor="middle">' + esc(e[2].length > 24 ? e[2].slice(0, 22) + '…' : e[2]) + '</text>');
            }
        });
        svg.innerHTML = parts.join('');
        return {canvas: canvas, el: el, svg: svg};
    }

    function highlight(view, path, opts) {
        opts = opts || {};
        var onPath = {};
        path.forEach(function (id) { onPath[id] = true; });
        view.canvas.classList.toggle('md-dim', path.length > 1 || !!opts.done);
        Object.keys(view.el).forEach(function (id) {
            var d = view.el[id];
            d.classList.toggle('on-path', !!onPath[id]);
            d.classList.toggle('current', id === opts.current);
            d.classList.toggle('done', !!(opts.done && opts.done.indexOf(id) >= 0));
        });
        var pairs = {};
        for (var i = 0; i + 1 < path.length; i++) pairs[path[i] + '>' + path[i + 1]] = true;
        view.svg.querySelectorAll('.md-edge').forEach(function (p) {
            p.classList.toggle('on', !!pairs[p.getAttribute('data-e')]);
        });
        if (opts.current && view.el[opts.current] && opts.scroll !== false) {
            var wrap = view.canvas.parentElement, n = view.el[opts.current];
            var top = n.offsetTop - wrap.clientHeight / 3, left = n.offsetLeft - wrap.clientWidth / 2 + NODE_W / 2;
            wrap.scrollTo({top: Math.max(top, 0), left: Math.max(left, 0), behavior: 'smooth'});
        }
    }

    window.SamiDiagram = {walk: walk, render: render, highlight: highlight, esc: esc, byId: byId};
})();
