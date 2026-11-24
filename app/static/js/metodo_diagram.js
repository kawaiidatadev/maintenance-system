/* Diagramas de decisión de SAMI: dibujo por capas con rutas limpias + zoom/ajuste + recorrido. Sin dependencias. */
(function () {
    'use strict';

    var KIND_LABEL = {question: 'Decisión', choice: 'Elección', switch_max: 'Cálculo', set: 'Resultado parcial',
        end: 'Resultado', step: 'Paso'};
    var KIND_ICON = {question: 'fa-question', choice: 'fa-list-ul', switch_max: 'fa-calculator', set: 'fa-flag',
        end: 'fa-flag-checkered', step: 'fa-arrow-right'};
    var NODE_W = 230, GAP = 36, PAD = 36, DUMMY = 18;

    function esc(s) {
        return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
            return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c];
        });
    }
    function byId(tree) { var m = {}; tree.nodes.forEach(function (n) { m[n.id] = n; }); return m; }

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

    /* Capas (camino más largo), nodos ficticios para aristas largas y orden por baricentro */
    function buildLayers(tree) {
        var out = {}, state = {}, order = [], back = {}, level = {};
        tree.edges.forEach(function (e) { (out[e[0]] = out[e[0]] || []).push(e[1]); });
        (function dfs(u) {
            state[u] = 1;
            (out[u] || []).forEach(function (v) {
                if (state[v] === 1) back[u + '>' + v] = true; else if (!state[v]) dfs(v);
            });
            state[u] = 2; order.push(u);
        })(tree.start);
        order.reverse();
        order.forEach(function (u) { level[u] = level[u] || 0; });
        order.forEach(function (u) {
            (out[u] || []).forEach(function (v) {
                if (!back[u + '>' + v]) level[v] = Math.max(level[v] || 0, level[u] + 1);
            });
        });
        var rows = [], links = [], chains = [], count = 0;
        order.forEach(function (u) { (rows[level[u]] = rows[level[u]] || []).push(u); });
        tree.edges.forEach(function (e) {
            if (level[e[0]] == null || level[e[1]] == null) return;
            if (back[e[0] + '>' + e[1]]) { chains.push({edge: e, back: true, ids: [e[0], e[1]]}); return; }
            var ids = [e[0]];
            for (var l = level[e[0]] + 1; l < level[e[1]]; l++) {
                var d = '__d' + (count++);
                rows[l].push(d); ids.push(d);
            }
            ids.push(e[1]);
            for (var k = 0; k + 1 < ids.length; k++) links.push([ids[k], ids[k + 1]]);
            chains.push({edge: e, back: false, ids: ids});
        });
        var up = {}, down = {};
        links.forEach(function (l) { (down[l[0]] = down[l[0]] || []).push(l[1]); (up[l[1]] = up[l[1]] || []).push(l[0]); });
        function index() { var p = {}; rows.forEach(function (r) { r.forEach(function (u, i) { p[u] = i; }); }); return p; }
        function crossings() {
            var p = index(), total = 0;
            for (var r = 0; r + 1 < rows.length; r++) {
                var es = links.filter(function (l) { return rows[r].indexOf(l[0]) >= 0; });
                for (var i = 0; i < es.length; i++) for (var j = i + 1; j < es.length; j++)
                    if ((p[es[i][0]] - p[es[j][0]]) * (p[es[i][1]] - p[es[j][1]]) < 0) total++;
            }
            return total;
        }
        function sweep(list, nb) {
            list.forEach(function (row) {
                var p = index();
                var key = {};
                row.forEach(function (u, i) {
                    var ns = nb[u] || [];
                    key[u] = ns.length ? ns.reduce(function (s, v) { return s + p[v] / Math.max(1, rowOf(v).length - 1 || 1); }, 0) / ns.length * 1000 + i * 0.01 : (i / Math.max(1, row.length - 1 || 1)) * 1000;
                });
                row.sort(function (a, b) { return key[a] - key[b]; });
            });
        }
        function rowOf(u) { for (var i = 0; i < rows.length; i++) if (rows[i].indexOf(u) >= 0) return rows[i]; return []; }
        var best = rows.map(function (r) { return r.slice(); }), bestC = crossings();
        for (var t = 0; t < 10 && bestC > 0; t++) {
            sweep(rows.slice(1), up);
            sweep(rows.slice(0, -1).reverse(), down);
            var c = crossings();
            if (c < bestC) { bestC = c; best = rows.map(function (r) { return r.slice(); }); }
        }
        return {rows: best, up: up, down: down, chains: chains};
    }

    /* Coordenada transversal: cada nodo tiende al centro de sus vecinos sin encimarse */
    function assign(lay, size) {
        var pos = {};
        lay.rows.forEach(function (row) {
            var x = 0;
            row.forEach(function (u) { pos[u] = x + size(u) / 2; x += size(u) + GAP; });
            var shift = x / 2; row.forEach(function (u) { pos[u] -= shift; });
        });
        function relax(row, nb) {
            var want = row.map(function (u) {
                var ns = nb[u] || [];
                return ns.length ? ns.reduce(function (s, v) { return s + pos[v]; }, 0) / ns.length : pos[u];
            });
            // Bloques fusionados (mínimos cuadrados con orden fijo)
            var blocks = [], off = 0, offs = [];
            row.forEach(function (u, i) {
                if (i) off += size(row[i - 1]) / 2 + size(u) / 2 + GAP;
                offs.push(off);
                var b = {sum: want[i] - off, n: 1, from: i, to: i};
                blocks.push(b);
                while (blocks.length > 1) {
                    var q = blocks[blocks.length - 1], p = blocks[blocks.length - 2];
                    if (p.sum / p.n <= q.sum / q.n) break;
                    p.sum += q.sum; p.n += q.n; p.to = q.to; blocks.pop();
                }
            });
            blocks.forEach(function (b) { for (var i = b.from; i <= b.to; i++) pos[row[i]] = b.sum / b.n + offs[i]; });
        }
        for (var t = 0; t < 12; t++) {
            lay.rows.slice(1).forEach(function (r) { relax(r, lay.up); });
            lay.rows.slice(0, -1).reverse().forEach(function (r) { relax(r, lay.down); });
        }
        lay.rows.slice(1).forEach(function (r) { relax(r, lay.up); });
        return pos;
    }

    function nodeHtml(n) {
        var title = n.type === 'end' ? n.title : n.text, detail = n.type === 'end' ? n.text : (n.detail || '');
        return '<div class="md-node t-' + n.type + (n.tone ? ' tone-' + n.tone : '') + '" data-id="' + esc(n.id) + '" title="' + esc(n.help || detail || '') + '">' +
            '<div class="md-kind"><i class="fas ' + (KIND_ICON[n.type] || 'fa-circle') + '"></i><span>' + esc(KIND_LABEL[n.type] || n.type) + '</span></div>' +
            '<div class="md-text">' + esc(title) + '</div>' +
            (detail ? '<div class="md-detail">' + esc(detail) + '</div>' : '') +
            (n.who ? '<div class="md-who"><i class="fas fa-user"></i> ' + esc(n.who) + '</div>' : '') + '</div>';
    }

    /* Trazo con esquinas redondeadas */
    function rounded(pts) {
        var d = 'M' + pts[0][0] + ',' + pts[0][1], R = 12;
        for (var i = 1; i < pts.length - 1; i++) {
            var a = pts[i - 1], b = pts[i], c = pts[i + 1];
            var l1 = Math.hypot(b[0] - a[0], b[1] - a[1]), l2 = Math.hypot(c[0] - b[0], c[1] - b[1]), r = Math.min(R, l1 / 2, l2 / 2);
            if (r < 0.5) { d += ' L' + b[0] + ',' + b[1]; continue; }
            d += ' L' + (b[0] - (b[0] - a[0]) / l1 * r) + ',' + (b[1] - (b[1] - a[1]) / l1 * r) +
                ' Q' + b[0] + ',' + b[1] + ' ' + (b[0] + (c[0] - b[0]) / l2 * r) + ',' + (b[1] + (c[1] - b[1]) / l2 * r);
        }
        var e = pts[pts.length - 1];
        return d + ' L' + e[0] + ',' + e[1];
    }

    function render(host, tree) {
        var nodes = byId(tree), view = {el: {}, scale: 1, x: 0, y: 0, dir: 'TB', state: null};
        try { view.dir = localStorage.getItem('sami.diagram.dir') || 'TB'; } catch (e) {}
        host.classList.add('md-host');
        host.innerHTML = '<div class="md-toolbar" role="toolbar" aria-label="Ajustes del diagrama">' +
            '<button type="button" data-z="out" title="Alejar"><i class="fas fa-search-minus"></i></button>' +
            '<span class="md-zoom">100%</span>' +
            '<button type="button" data-z="in" title="Acercar"><i class="fas fa-search-plus"></i></button>' +
            '<button type="button" data-z="fit" title="Ver todo"><i class="fas fa-compress-arrows-alt"></i></button>' +
            '<button type="button" data-z="width" title="Ajustar al ancho"><i class="fas fa-arrows-alt-h"></i></button>' +
            '<button type="button" data-z="one" title="Tamaño real">1:1</button>' +
            '<button type="button" data-z="cur" title="Ir al punto actual"><i class="fas fa-crosshairs"></i></button>' +
            '<button type="button" data-z="dir" title="Cambiar orientación"><i class="fas fa-retweet"></i></button>' +
            '<button type="button" data-z="full" title="Pantalla completa"><i class="fas fa-expand"></i></button>' +
            '<button type="button" data-z="print" title="Imprimir"><i class="fas fa-print"></i></button></div>' +
            '<div class="md-view" tabindex="0" aria-label="Diagrama: arrastra para mover, Ctrl + rueda para acercar"><div class="md-canvas"><svg></svg></div></div>';
        var box = host.querySelector('.md-view'), canvas = host.querySelector('.md-canvas'), svg = canvas.querySelector('svg');
        view.canvas = canvas; view.svg = svg; view.box = box;
        canvas.insertAdjacentHTML('beforeend', tree.nodes.map(nodeHtml).join(''));
        canvas.querySelectorAll('.md-node').forEach(function (d) { view.el[d.getAttribute('data-id')] = d; });

        function draw() {
            var TB = view.dir === 'TB', lay = buildLayers(tree), LAYER_GAP = TB ? 72 : 150;
            function w(u) { return view.el[u] ? NODE_W : DUMMY; }
            function h(u) { return view.el[u] ? view.el[u].offsetHeight : DUMMY; }
            var pos = assign(lay, TB ? w : h), depth = [], acc = PAD;
            lay.rows.forEach(function (row) {
                var m = Math.max.apply(null, row.map(function (u) { return TB ? h(u) : w(u); }));
                depth.push({start: acc, size: m}); acc += m + LAYER_GAP;
            });
            var min = Infinity, max = -Infinity;
            Object.keys(pos).forEach(function (u) { var s = (TB ? w(u) : h(u)) / 2; min = Math.min(min, pos[u] - s); max = Math.max(max, pos[u] + s); });
            var hasBack = lay.chains.some(function (c) { return c.back; });
            var cross = max - min + PAD * 2 + (hasBack ? 46 : 0), main = acc - LAYER_GAP + PAD, B = {};
            lay.rows.forEach(function (row, r) {
                row.forEach(function (u) {
                    var c = pos[u] - min + PAD, m = depth[r].start + depth[r].size / 2, ww = w(u), hh = h(u);
                    B[u] = TB ? {x: c - ww / 2, y: m - hh / 2, w: ww, h: hh, cx: c, cy: m} : {x: m - ww / 2, y: c - hh / 2, w: ww, h: hh, cx: m, cy: c};
                    if (view.el[u]) { view.el[u].style.left = B[u].x + 'px'; view.el[u].style.top = B[u].y + 'px'; }
                });
            });
            view.w = TB ? cross : main; view.h = TB ? main : cross;
            canvas.style.width = view.w + 'px'; canvas.style.height = view.h + 'px';
            svg.setAttribute('width', view.w); svg.setAttribute('height', view.h);
            var html = '<defs>' + ['', '-on'].map(function (k) {
                return '<marker id="mdArrow' + k + '" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" markerUnits="userSpaceOnUse" orient="auto">' +
                    '<path class="md-arrow' + k + '" d="M0,0 L10,5 L0,10 z"></path></marker>';
            }).join('') + '</defs>', labels = '';
            // Reparto de puertos de salida/entrada para que no salgan todas del mismo punto
            var outs = {}, ins = {};
            lay.chains.forEach(function (c) { if (!c.back) { (outs[c.ids[0]] = outs[c.ids[0]] || []).push(c); (ins[c.ids[c.ids.length - 1]] = ins[c.ids[c.ids.length - 1]] || []).push(c); } });
            function port(list, c, idx) {
                var key = TB ? 'cx' : 'cy';
                var s = list.slice().sort(function (a, b) { return B[idx < 0 ? a.ids[a.ids.length - 2] : a.ids[1]][key] - B[idx < 0 ? b.ids[b.ids.length - 2] : b.ids[1]][key]; });
                return s.indexOf(c) - (s.length - 1) / 2;
            }
            lay.chains.forEach(function (c) {
                var a = B[c.ids[0]], z = B[c.ids[c.ids.length - 1]], pts, lab;
                if (c.back) {
                    var ra = depth[rowIdx(lay, c.ids[0])], rz = depth[rowIdx(lay, c.ids[1])];
                    var g1 = ra.start + ra.size + 16, g2 = rz.start - 16, side = (TB ? view.w : view.h) - 18;
                    if (TB) { pts = [[a.cx + a.w * .34, a.y + a.h], [a.cx + a.w * .34, g1], [side, g1], [side, g2], [z.cx + z.w * .34, g2], [z.cx + z.w * .34, z.y - 1]]; }
                    else { pts = [[a.x + a.w, a.cy + a.h * .34], [g1, a.cy + a.h * .34], [g1, side], [g2, side], [g2, z.cy + z.h * .34], [z.x - 1, z.cy + z.h * .34]]; }
                    lab = TB ? [side, (g1 + g2) / 2] : [(g1 + g2) / 2, side];
                } else {
                    var no = outs[c.ids[0]].length, ni = ins[c.ids[c.ids.length - 1]].length;
                    var po = port(outs[c.ids[0]], c, 1) * Math.min(64, (TB ? a.w : a.h) * .7 / no), pi = port(ins[c.ids[c.ids.length - 1]], c, -1) * Math.min(34, (TB ? z.w : z.h) * .7 / ni);
                    var way = c.ids.slice(1, -1).map(function (u) { return B[u]; });
                    var gapOut = Math.min(64, (TB ? a.w : a.h) * .7 / no), atEnd = no > 2 && e2len(c) > (TB ? gapOut : 999) || no > 2 && !TB;
                    var slot = port(outs[c.ids[0]], c, 1) * 5;
                    if (TB) {
                        var cur = [a.cx + po, a.y + a.h]; pts = [cur];
                        way.concat([null]).forEach(function (d, i) {
                            var tx = d ? d.cx : z.cx + pi, row = depth[rowIdx(lay, c.ids[i])];
                            var my = row.start + row.size + LAYER_GAP / 2 + slot;
                            pts.push([cur[0], my], [tx, my]); cur = [tx, my];
                        });
                        pts.push([cur[0], z.y - 1]);
                        lab = atEnd ? [cur[0], z.y - 17] : [pts[0][0], pts[0][1] + 15];
                    } else {
                        var cu = [a.x + a.w, a.cy + po]; pts = [cu];
                        way.concat([null]).forEach(function (d, i) {
                            var ty = d ? d.cy : z.cy + pi, row = depth[rowIdx(lay, c.ids[i])];
                            var mx = row.start + row.size + LAYER_GAP / 2 + slot;
                            pts.push([mx, cu[1]], [mx, ty]); cu = [mx, ty];
                        });
                        pts.push([z.x - 1, cu[1]]);
                        lab = atEnd ? [z.x - 14 - e2len(c) / 2, cu[1] - 12] : [pts[0][0] + e2len(c) / 2 + 3, pts[0][1]];
                    }
                }
                var e = c.edge, key = esc(e[0] + '>' + e[1]);
                pts = pts.filter(function (p, i) { return !i || Math.abs(p[0] - pts[i - 1][0]) > .5 || Math.abs(p[1] - pts[i - 1][1]) > .5; });
                html += '<path class="md-edge' + (c.back ? ' back' : '') + '" data-e="' + key + '" d="' + rounded(pts) + '" marker-end="url(#mdArrow)"></path>';
                if (e[2]) {
                    var txt = e[2].length > 20 ? e[2].slice(0, 19) + '…' : e[2], lw = txt.length * 6.6 + 12;
                    var kind = e[2] === 'Sí' ? ' yes' : e[2] === 'No' ? ' no' : '';
                    labels += '<g class="md-lab' + kind + '" data-e="' + key + '"><title>' + esc(e[2]) + '</title><rect x="' + (lab[0] - lw / 2) + '" y="' + (lab[1] - 9) + '" width="' + lw + '" height="18" rx="9"></rect>' +
                        '<text x="' + lab[0] + '" y="' + (lab[1] + 4) + '" text-anchor="middle">' + esc(txt) + '</text></g>';
                }
            });
            svg.innerHTML = html + labels;
        }
        function e2len(c) { var t = c.edge[2] || ''; return Math.min(t.length, 20) * 6.6 + 14; }
        function rowIdx(lay, u) { for (var i = 0; i < lay.rows.length; i++) if (lay.rows[i].indexOf(u) >= 0) return i; return 0; }

        function apply() {
            canvas.style.transform = 'translate(' + view.x + 'px,' + view.y + 'px) scale(' + view.scale + ')';
            host.querySelector('.md-zoom').textContent = Math.round(view.scale * 100) + '%';
        }
        function zoomTo(s, cx, cy) {
            s = Math.min(2.5, Math.max(.2, s));
            cx = cx == null ? box.clientWidth / 2 : cx; cy = cy == null ? box.clientHeight / 2 : cy;
            view.x = cx - (cx - view.x) * s / view.scale; view.y = cy - (cy - view.y) * s / view.scale;
            view.scale = s; apply();
        }
        view.fit = function (mode) {
            var W = box.clientWidth, H = box.clientHeight;
            if (!W || !H) return;
            var s = mode === 'width' ? W / view.w : Math.min(W / view.w, H / view.h);
            view.scale = Math.min(1.25, Math.max(.2, s * .98));
            view.x = (W - view.w * view.scale) / 2;
            view.y = Math.max(8, (H - view.h * view.scale) / 2);
            if (view.h * view.scale > H) view.y = 8;
            apply();
        };
        view.home = function () {   // arranque legible: completo si cabe; si no, desde el inicio y centrado
            var W = box.clientWidth, H = box.clientHeight;
            if (!W || !H) return;
            var all = Math.min(W / view.w, H / view.h) * .98;
            if (all >= .72) return view.fit();
            view.scale = Math.min(1, Math.max(.8, Math.min(1, W / view.w * .98)));
            var s = view.el[tree.start];
            view.x = view.dir === 'TB' ? W / 2 - (s.offsetLeft + s.offsetWidth / 2) * view.scale : 8;
            view.y = view.dir === 'TB' ? 4 : H / 2 - (s.offsetTop + s.offsetHeight / 2) * view.scale;
            if (view.w * view.scale <= W) view.x = (W - view.w * view.scale) / 2;
            apply();
        };
        view.center = function (id) {
            var d = view.el[id];
            if (!d) return;
            if (view.scale < .75) view.scale = .85;
            view.x = box.clientWidth / 2 - (d.offsetLeft + d.offsetWidth / 2) * view.scale;
            view.y = box.clientHeight * .4 - (d.offsetTop + d.offsetHeight / 2) * view.scale;
            apply();
        };
        host.querySelector('.md-toolbar').addEventListener('click', function (ev) {
            var b = ev.target.closest('button'), z = b && b.getAttribute('data-z');
            if (!z) return;
            if (z === 'in') zoomTo(view.scale * 1.2);
            if (z === 'out') zoomTo(view.scale / 1.2);
            if (z === 'one') zoomTo(1);
            if (z === 'fit') view.fit();
            if (z === 'width') view.fit('width');
            if (z === 'cur' && view.state && view.state.current) view.center(view.state.current);
            if (z === 'dir') {
                view.dir = view.dir === 'TB' ? 'LR' : 'TB';
                try { localStorage.setItem('sami.diagram.dir', view.dir); } catch (e) {}
                draw(); if (view.state) paint(); view.home(); if (view.state && view.state.follow) view.center(view.state.current);
            }
            if (z === 'full') { if (document.fullscreenElement) document.exitFullscreen(); else if (host.requestFullscreen) host.requestFullscreen(); }
            if (z === 'print') { document.body.classList.add('md-printing'); view.fit(); window.print(); document.body.classList.remove('md-printing'); }
        });
        document.addEventListener('fullscreenchange', function () { setTimeout(function () { view.fit(); }, 120); });
        box.addEventListener('wheel', function (ev) {
            if (!ev.ctrlKey && !document.fullscreenElement) return;
            ev.preventDefault();
            var r = box.getBoundingClientRect();
            zoomTo(view.scale * (ev.deltaY < 0 ? 1.12 : 1 / 1.12), ev.clientX - r.left, ev.clientY - r.top);
        }, {passive: false});
        var drag = null, pinch = null, pointers = {};
        box.addEventListener('pointerdown', function (ev) {
            pointers[ev.pointerId] = ev; drag = {x: ev.clientX - view.x, y: ev.clientY - view.y, sx: ev.clientX, sy: ev.clientY, moved: false};
        });
        window.addEventListener('pointermove', function (ev) {
            if (!pointers[ev.pointerId]) return;
            pointers[ev.pointerId] = ev;
            var ids = Object.keys(pointers);
            if (ids.length === 2) {
                var p = pointers[ids[0]], q = pointers[ids[1]], dist = Math.hypot(p.clientX - q.clientX, p.clientY - q.clientY), r = box.getBoundingClientRect();
                if (pinch) zoomTo(view.scale * dist / pinch, (p.clientX + q.clientX) / 2 - r.left, (p.clientY + q.clientY) / 2 - r.top);
                pinch = dist; return;
            }
            if (!drag) return;
            if (Math.abs(ev.clientX - drag.sx) + Math.abs(ev.clientY - drag.sy) > 5) drag.moved = true;
            if (drag.moved) { view.x = ev.clientX - drag.x; view.y = ev.clientY - drag.y; box.classList.add('dragging'); apply(); }
        });
        function stop(ev) { delete pointers[ev.pointerId]; pinch = null; view.justDragged = !!(drag && drag.moved); drag = null; box.classList.remove('dragging'); }
        window.addEventListener('pointerup', stop); window.addEventListener('pointercancel', stop);
        box.addEventListener('keydown', function (ev) {
            var k = ev.key, step = 60;
            if (k === '+') zoomTo(view.scale * 1.2); else if (k === '-') zoomTo(view.scale / 1.2); else if (k === '0') view.fit();
            else if (k === 'ArrowLeft') view.x += step; else if (k === 'ArrowRight') view.x -= step;
            else if (k === 'ArrowUp') view.y += step; else if (k === 'ArrowDown') view.y -= step; else return;
            ev.preventDefault(); apply();
        });
        var lastW = 0;
        if (window.ResizeObserver) new ResizeObserver(function () { if (box.clientWidth && Math.abs(box.clientWidth - lastW) > 40) { lastW = box.clientWidth; view.home(); if (view.state && view.state.follow) view.center(view.state.current); } }).observe(box);

        function paint() {
            var st = view.state, on = {}, pairs = {};
            st.path.forEach(function (id, i) { on[id] = true; if (i) pairs[st.path[i - 1] + '>' + id] = true; });
            canvas.classList.toggle('md-dim', st.path.length > 1 || !!st.done);
            Object.keys(view.el).forEach(function (id) {
                var c = view.el[id].classList;
                c.toggle('on-path', !!on[id]); c.toggle('current', id === st.current); c.toggle('done', !!(st.done && st.done.indexOf(id) >= 0));
            });
            svg.querySelectorAll('[data-e]').forEach(function (p) {
                var is = !!pairs[p.getAttribute('data-e')];
                p.classList.toggle('on', is);
                if (p.tagName === 'path') p.setAttribute('marker-end', 'url(#mdArrow' + (is ? '-on' : '') + ')');
            });
        }
        view.paint = paint;
        draw(); view.home();
        if (document.fonts && document.fonts.ready) document.fonts.ready.then(function () { draw(); if (view.state) paint(); view.home(); if (view.state && view.state.follow) view.center(view.state.current); });
        return view;
    }

    function highlight(view, path, opts) {
        opts = opts || {};
        view.state = {path: path, current: opts.current, done: opts.done, follow: opts.scroll !== false && path.length > 1};
        view.paint();
        if (view.state.follow) view.center(opts.current);
    }

    window.SamiDiagram = {walk: walk, render: render, highlight: highlight, esc: esc, byId: byId};
})();
