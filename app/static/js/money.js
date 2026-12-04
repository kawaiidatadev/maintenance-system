/* Montos: separador de miles mientras se escribe y la cantidad en letras debajo del campo.
 * Aplica a los campos de dinero (por su nombre: costo, precio, monto, sueldo, presupuesto… o data-money). Al enviar el
 * formulario se quitan las comas, así el servidor recibe el número tal cual. data-no-money lo desactiva en un campo. */
(function () {
    'use strict';
    var MONEY = /(^|_)(cost|costo|costs|price|precio|amount|monto|importe|salary|sueldo|salario|budget|presupuesto|monthly_salary|extra_monthly|replacement_cost|purchase_cost|downtime_cost|equipment_cost|shipping_cost|unit_price|line_price|repair_cost|valor|value_mxn)($|_)/i;
    var UNITS = ['cero', 'uno', 'dos', 'tres', 'cuatro', 'cinco', 'seis', 'siete', 'ocho', 'nueve', 'diez', 'once', 'doce', 'trece', 'catorce', 'quince',
        'dieciséis', 'diecisiete', 'dieciocho', 'diecinueve', 'veinte', 'veintiuno', 'veintidós', 'veintitrés', 'veinticuatro', 'veinticinco',
        'veintiséis', 'veintisiete', 'veintiocho', 'veintinueve'];
    var TENS = ['', '', 'veinte', 'treinta', 'cuarenta', 'cincuenta', 'sesenta', 'setenta', 'ochenta', 'noventa'];
    var HUNDREDS = ['', 'ciento', 'doscientos', 'trescientos', 'cuatrocientos', 'quinientos', 'seiscientos', 'setecientos', 'ochocientos', 'novecientos'];
    var CUR = {MXN: ['peso', 'pesos', 'M.N.'], USD: ['dólar', 'dólares', 'USD'], EUR: ['euro', 'euros', 'EUR'], CAD: ['dólar canadiense', 'dólares canadienses', 'CAD'],
        GBP: ['libra', 'libras', 'GBP'], JPY: ['yen', 'yenes', 'JPY']};
    function below1000(n) {
        if (!n) return '';
        if (n === 100) return 'cien';
        var h = Math.floor(n / 100), r = n % 100, out = h ? [HUNDREDS[h]] : [];
        if (r) out.push(r < 30 ? UNITS[r] : TENS[Math.floor(r / 10)] + (r % 10 ? ' y ' + UNITS[r % 10] : ''));
        return out.join(' ');
    }
    function words(n) {
        n = Math.floor(Math.abs(n));
        if (!n) return 'cero';
        var out = [], q;
        q = Math.floor(n / 1e12); if (q) { out.push(q === 1 ? 'un billón' : words(q) + ' billones'); n %= 1e12; }
        q = Math.floor(n / 1e6); if (q) { out.push(q === 1 ? 'un millón' : words(q) + ' millones'); n %= 1e6; }
        q = Math.floor(n / 1e3); if (q) { out.push(q === 1 ? 'mil' : below1000(q) + ' mil'); n %= 1e3; }
        if (n) out.push(below1000(n));
        return out.join(' ').replace(/veintiuno mil/g, 'veintiún mil').replace(/(^|\s)uno mil/g, '$1un mil');
    }
    function amountWords(v, code) {
        if (v === null || isNaN(v)) return '';
        var neg = v < 0, a = Math.round(Math.abs(v) * 100) / 100, whole = Math.floor(a), cents = Math.round((a - whole) * 100);
        var w = words(whole), c = CUR[(code || '').toUpperCase()];
        if (!code) return (neg ? 'menos ' : '') + w + (cents ? ' punto ' + words(cents) : '');
        var noun = c ? (whole === 1 ? c[0] : c[1]) : code.toUpperCase();
        if (/veintiuno$/.test(w)) w = w.replace(/veintiuno$/, 'veintiún'); else if (/uno$/.test(w)) w = w.slice(0, -1);
        if (whole && whole % 1e6 === 0) noun = 'de ' + noun;
        return (neg ? 'menos ' : '') + w + ' ' + noun + ' ' + (cents < 10 ? '0' : '') + cents + '/100' + (c ? ' ' + c[2] : '');
    }
    window.SAMI_MONEY = {words: amountWords, integerWords: words};

    function raw(s) { s = String(s || '').replace(/[^\d.\-]/g, ''); return s; }
    function group(s) {                       // «1234567.5» → «1,234,567.5» conservando lo que se escribe
        var neg = s.charAt(0) === '-', parts = s.replace(/-/g, '').split('.');
        var int = parts[0].replace(/^0+(?=\d)/, '').replace(/\B(?=(\d{3})+(?!\d))/g, ',');
        return (neg ? '-' : '') + int + (parts.length > 1 ? '.' + parts.slice(1).join('').slice(0, 4) : '');
    }
    function currencyOf(el) {
        var f = el.form || document, sel = el.dataset.currency ? document.getElementById(el.dataset.currency) : null;
        sel = sel || f.querySelector('[name="currency_code"]');
        return sel && sel.value ? sel.value : (el.dataset.currencyCode || 'MXN');
    }
    function note(el) {
        var box = el.closest('.input-group') || el, n = box.nextElementSibling;
        if (!n || !n.classList.contains('money-words')) {
            n = document.createElement('div');
            n.className = 'form-text money-words';
            n.setAttribute('aria-live', 'polite');
            box.insertAdjacentElement('afterend', n);
        }
        var v = parseFloat(raw(el.value));
        n.textContent = el.value.trim() === '' || isNaN(v) ? '' : amountWords(v, currencyOf(el));
    }
    function isMoney(el) {
        if (!el || el.tagName !== 'INPUT' || el.dataset.noMoney !== undefined || el.readOnly && !el.dataset.money) return false;
        if (!(el.type === 'number' || el.type === 'text' || el.dataset.moneyDone)) return false;
        return el.dataset.money !== undefined || MONEY.test(el.name || '');
    }
    function enhance(el) {
        if (el.dataset.moneyDone || !isMoney(el)) return;
        el.dataset.moneyDone = '1';
        var min = el.getAttribute('min');
        if (el.type === 'number') { el.type = 'text'; el.inputMode = 'decimal'; el.autocomplete = 'off'; }
        if (min !== null) el.dataset.moneyMin = min;
        if (el.value) el.value = group(raw(el.value));
        note(el);
    }
    function scan(root) { (root || document).querySelectorAll('input').forEach(enhance); }
    document.addEventListener('input', function (e) {
        var el = e.target;
        if (!el.dataset || !el.dataset.moneyDone) {
            if (el.name === 'currency_code' || el.tagName === 'SELECT') {
                (el.form || document).querySelectorAll('input[data-money-done]').forEach(note);
            }
            return;
        }
        var pos = el.selectionStart, before = el.value.slice(0, pos).replace(/[^\d.\-]/g, '').length;
        el.value = group(raw(el.value));
        var i = 0, count = 0;                 // vuelve a poner el cursor después del mismo número de dígitos
        while (i < el.value.length && count < before) { if (/[\d.\-]/.test(el.value[i])) count++; i++; }
        try { el.setSelectionRange(i, i); } catch (err) { /* nada */ }
        note(el);
    });
    document.addEventListener('change', function (e) {
        if (e.target.tagName === 'SELECT') (e.target.form || document).querySelectorAll('input[data-money-done]').forEach(note);
    });
    // Al enviar: sin comas (captura, para ir antes de cualquier otro manejador)
    document.addEventListener('submit', function (e) {
        e.target.querySelectorAll('input[data-money-done]').forEach(function (el) { el.value = raw(el.value); });
    }, true);
    var oldSubmit = HTMLFormElement.prototype.submit;
    HTMLFormElement.prototype.submit = function () {
        this.querySelectorAll('input[data-money-done]').forEach(function (el) { el.value = raw(el.value); });
        return oldSubmit.apply(this, arguments);
    };
    // ---- v2.23: los importes que se MUESTRAN (fichas, totales, tablas) también llevan su cantidad en letra.
    // Reconoce «$1,250.00», «US$1,000.00 USD», «€80.00», «18,500.00 MXN»… La moneda sale del símbolo o del código ISO;
    // «$» solo es la moneda base. En tablas se escribe debajo (o sólo al pasar el ratón si así se configuró).
    // data-no-words en un elemento lo excluye a él y a su contenido.
    var SYMBOLS = {'US$': 'USD', 'USD$': 'USD', 'CA$': 'CAD', 'C$': 'CAD', 'MX$': 'MXN', '€': 'EUR', '£': 'GBP', '¥': 'JPY'};
    var SHOWN = /^\s*(-)?\s*(US\$|USD\$|CA\$|C\$|MX\$|€|£|¥|\$)?\s*(-)?\s*(\d{1,3}(?:,\d{3})+|\d+)(\.\d{1,2})?\s*(MXN|USD|EUR|CAD|GBP|JPY|M\.N\.)?\s*$/;
    function shownAmount(text) {
        var m = SHOWN.exec(text);
        if (!m || (!m[2] && !m[6])) return null;          // sin símbolo ni código no es dinero (puede ser una cantidad)
        var value = parseFloat(m[4].replace(/,/g, '') + (m[5] || ''));
        if (isNaN(value)) return null;
        if (m[1] || m[3]) value = -value;
        var code = m[6] === 'M.N.' ? 'MXN' : m[6];
        if (!code) code = SYMBOLS[m[2]] || (document.body.dataset.moneyBase || 'MXN');
        return {value: value, code: code};
    }
    function describeShown(el) {
        if (el.dataset.wordsDone || el.children.length > 1) return;
        if (el.children.length === 1 && !/^(SMALL|SPAN)$/.test(el.children[0].tagName)) return;
        if (el.closest('[data-no-words], script, style, option, button, label, .money-words, .money-shown-words, nav, .navbar, .dropdown-menu, canvas, svg, input, select, textarea')) return;
        var text = el.textContent;
        if (!text || text.length > 40) return;
        var amount = shownAmount(text);
        if (!amount) return;
        el.dataset.wordsDone = '1';
        var phrase = amountWords(amount.value, amount.code);
        var box = el.parentElement;                     // ya hay letra escrita por el servidor al lado
        if (box && /\d\d\/100/.test(box.textContent.replace(text, ''))) return;
        el.title = el.title || phrase;
        var inTable = !!el.closest('td, th');
        if (inTable && document.body.dataset.moneyTableWords === '0') return;
        var n = document.createElement('div');
        n.className = 'money-shown-words';
        n.textContent = phrase;
        n.style.cssText = 'font-size:.72em;font-style:italic;font-weight:normal;opacity:.75;line-height:1.15;white-space:normal';
        if (/^(TD|TH|DD|DIV|LI|P)$/.test(el.tagName)) el.appendChild(n); else el.insertAdjacentElement('afterend', n);
    }
    function scanShown(root) {
        var main = root && root.nodeType === 1 ? root : (document.querySelector('main') || document.body);
        if (!main.querySelectorAll) return;
        var nodes = main.querySelectorAll('td, dd, strong, b, span, div, li, p, h1, h2, h3, h4, h5, h6');
        for (var i = 0; i < nodes.length && i < 4000; i++) describeShown(nodes[i]);
    }
    window.SAMI_MONEY.parseShown = shownAmount;
    window.SAMI_MONEY.scanShown = scanShown;

    scan(document);
    scanShown();
    new MutationObserver(function (list) {
        list.forEach(function (m) { m.addedNodes.forEach(function (n) {
            if (n.nodeType !== 1 || n.classList.contains('money-shown-words') || n.classList.contains('money-words')) return;
            if (n.tagName === 'INPUT') enhance(n); else { scan(n); scanShown(n); }
        }); });
    }).observe(document.body, {childList: true, subtree: true});
})();
