/* Enlaces que modifican datos: se envían como POST (no se pueden abrir por accidente ni desde el historial) */
document.addEventListener('click', function (e) {
    var a = e.target.closest('a[data-post]');
    if (!a || e.defaultPrevented) return;
    e.preventDefault();
    var f = document.createElement('form'); f.method = 'POST'; f.action = a.dataset.post; document.body.appendChild(f); f.submit();
}, false);
/* Encabezado que se aparta al bajar, y botón de menú. Sólo usa transform: nunca cambia el alto de la página. */
(function () {
    'use strict';
    var top = document.getElementById('samiTop'), root = document.documentElement;
    if (top) {
        var measure = function () { root.style.setProperty('--top-h', top.offsetHeight + 'px'); };
        measure();
        if (window.ResizeObserver) new ResizeObserver(measure).observe(top);
        else window.addEventListener('resize', measure);

        var anchor = Math.max(0, window.scrollY), hidden = false, ticking = false;
        var busy = function () {
            return top.contains(document.activeElement) && document.activeElement.matches(':focus-visible, input')
                || top.querySelector('.show') || document.body.classList.contains('modal-open');
        };
        var set = function (v) { if (v !== hidden) { hidden = v; root.classList.toggle('top-away', v); } };
        var update = function () {
            ticking = false;
            // Recorta el rebote elástico del navegador en ambos extremos
            var max = root.scrollHeight - window.innerHeight, y = Math.min(Math.max(0, window.scrollY), Math.max(0, max));
            root.classList.toggle('top-raised', y > 4);
            if (y < top.offsetHeight || busy()) { set(false); anchor = y; return; }
            if (hidden ? y > anchor : y < anchor) { anchor = y; return; }       // sigue en el mismo sentido
            if (Math.abs(y - anchor) < (hidden ? 24 : 64)) return;                // ignora movimientos pequeños
            if (!hidden && max - y < 4) return;                                  // al tocar el final no parpadea
            set(!hidden); anchor = y;
        };
        window.addEventListener('scroll', function () {
            if (!ticking) { ticking = true; requestAnimationFrame(update); }
        }, {passive: true});
        top.addEventListener('focusin', function () { if (busy()) set(false); });
        update();
    }

    // Botón ☰: en pantallas grandes pliega el menú; en chicas lo abre encima
    var bar = document.getElementById('samiSidebar'), btn = document.getElementById('samiSidebarToggle');
    var layout = document.querySelector('.sami-layout');
    if (!bar || !btn || !layout) return;
    var wide = window.matchMedia('(min-width: 992px)');
    function state() {
        var open = wide.matches ? !layout.classList.contains('sami-collapsed') : bar.classList.contains('show');
        btn.setAttribute('aria-expanded', open);
        btn.title = open ? 'Ocultar menú' : 'Mostrar menú';
    }
    try {
        var saved = localStorage.getItem('sami.sidebar');
        if (saved) layout.classList.toggle('sami-collapsed', saved === 'off');
    } catch (e) {}
    btn.addEventListener('click', function () {
        if (wide.matches) {
            var off = layout.classList.toggle('sami-collapsed');
            try { localStorage.setItem('sami.sidebar', off ? 'off' : 'on'); } catch (e) {}
            state();
        } else {
            bootstrap.Offcanvas.getOrCreateInstance(bar).toggle();
        }
    });
    bar.addEventListener('shown.bs.offcanvas', state);
    bar.addEventListener('hidden.bs.offcanvas', state);
    wide.addEventListener('change', function () {
        // Al agrandar la ventana no debe quedar abierto el panel ni su fondo oscuro
        var oc = bootstrap.Offcanvas.getInstance(bar);
        if (wide.matches && oc && bar.classList.contains('show')) oc.hide();
        state();
    });
    state();
})();
