// ============================================
// RAM DASHBOARD - JavaScript COMPLETO CON CORAZÓN FLOTANTE
// ============================================

// ========== VARIABLES GLOBALES ==========
const MTBF_TARGET = 500;        // horas
const AVAILABILITY_TARGET = 95; // %

let mtbfChart, availabilityChart, healthChart, paretoChart, bathtubChart;
let refreshInterval;
let selectedEquipment = '';
let selectedPeriod = 'all';
let darkMode = false;
let chartsInitialized = false;
let autoRefreshEnabled = true;
let currentFullData = [];

// ========== PALETAS DE COLORES ==========
const getColorPalette = () => {
    if (darkMode) {
        return {
            barBackground: 'rgba(54, 162, 235, 0.8)',
            barBorder: 'rgb(54, 162, 235)',
            availBackground: 'rgba(75, 192, 192, 0.8)',
            availBorder: 'rgb(75, 192, 192)',
            healthBackground: 'rgba(255, 99, 132, 0.7)',
            healthBorder: 'rgb(255, 99, 132)',
            paretoBackground: 'rgba(255, 206, 86, 0.8)',
            paretoBorder: 'rgb(255, 206, 86)',
            bathtubBackground: 'rgba(153, 102, 255, 0.3)',
            bathtubBorder: 'rgb(153, 102, 255)',
            targetLineColor: '#ff9800',
            textColor: '#ffffff',
            gridColor: 'rgba(255,255,255,0.1)'
        };
    } else {
        return {
            barBackground: 'rgba(54, 162, 235, 0.6)',
            barBorder: 'rgb(54, 162, 235)',
            availBackground: 'rgba(75, 192, 192, 0.6)',
            availBorder: 'rgb(75, 192, 192)',
            healthBackground: 'rgba(255, 99, 132, 0.6)',
            healthBorder: 'rgb(255, 99, 132)',
            paretoBackground: 'rgba(255, 206, 86, 0.6)',
            paretoBorder: 'rgb(255, 206, 86)',
            bathtubBackground: 'rgba(153, 102, 255, 0.2)',
            bathtubBorder: 'rgb(153, 102, 255)',
            targetLineColor: '#ff9800',
            textColor: '#333333',
            gridColor: 'rgba(0,0,0,0.1)'
        };
    }
};

// ========== DESTRUIR GRÁFICOS ==========
function destroyCharts() {
    if (mtbfChart) { mtbfChart.destroy(); mtbfChart = null; }
    if (availabilityChart) { availabilityChart.destroy(); availabilityChart = null; }
    if (healthChart) { healthChart.destroy(); healthChart = null; }
    if (paretoChart) { paretoChart.destroy(); paretoChart = null; }
    if (bathtubChart) { bathtubChart.destroy(); bathtubChart = null; }
    chartsInitialized = false;
}

// ========== INICIALIZAR GRÁFICOS ==========
function initCharts() {
    const mtbfCanvas = document.getElementById('mtbfChart');
    const availCanvas = document.getElementById('availabilityChart');
    const healthCanvas = document.getElementById('healthChart');
    const paretoCanvas = document.getElementById('paretoChart');
    const bathtubCanvas = document.getElementById('bathtubChart');

    if (!mtbfCanvas || !availCanvas || !healthCanvas || !paretoCanvas || !bathtubCanvas) {
        setTimeout(() => initCharts(), 100);
        return;
    }
    if (chartsInitialized) destroyCharts();

    const colors = getColorPalette();

    mtbfChart = new Chart(mtbfCanvas, {
        type: 'bar',
        data: { labels: [], datasets: [{ label: 'MTBF (h)', data: [], backgroundColor: colors.barBackground, borderColor: colors.barBorder, borderWidth: 1, yAxisID: 'y', order: 2 },
                { label: `Objetivo (${MTBF_TARGET} h)`, data: [], type: 'line', borderColor: colors.targetLineColor, borderWidth: 2, fill: false, pointRadius: 0, tension: 0, yAxisID: 'y', order: 1 }] },
        options: { responsive: true, maintainAspectRatio: true, plugins: { legend: { labels: { color: colors.textColor } } }, scales: { y: { ticks: { color: colors.textColor }, grid: { color: colors.gridColor } }, x: { ticks: { color: colors.textColor }, grid: { color: colors.gridColor } } } }
    });

    availabilityChart = new Chart(availCanvas, {
        type: 'bar',
        data: { labels: [], datasets: [{ label: 'Disponibilidad (%)', data: [], backgroundColor: colors.availBackground, borderColor: colors.availBorder, borderWidth: 1, yAxisID: 'y', order: 2 },
                { label: `Objetivo (${AVAILABILITY_TARGET}%)`, data: [], type: 'line', borderColor: colors.targetLineColor, borderWidth: 2, fill: false, pointRadius: 0, tension: 0, yAxisID: 'y', order: 1 }] },
        options: { responsive: true, scales: { y: { min: 0, max: 100, ticks: { color: colors.textColor }, grid: { color: colors.gridColor } }, x: { ticks: { color: colors.textColor }, grid: { color: colors.gridColor } } }, plugins: { legend: { labels: { color: colors.textColor } } } }
    });

    healthChart = new Chart(healthCanvas, {
        type: 'bar',
        data: { labels: [], datasets: [{ label: 'Health Score', data: [], backgroundColor: colors.healthBackground, borderColor: colors.healthBorder, borderWidth: 1, borderRadius: 4 }] },
        options: { indexAxis: 'y', responsive: true, maintainAspectRatio: true, plugins: { legend: { labels: { color: colors.textColor } } }, scales: { x: { beginAtZero: true, max: 100, title: { display: true, text: 'Puntuación (0-100)', color: colors.textColor }, ticks: { color: colors.textColor }, grid: { color: colors.gridColor } }, y: { ticks: { color: colors.textColor }, grid: { display: false } } } }
    });

    paretoChart = new Chart(paretoCanvas, {
        type: 'bar',
        data: { labels: [], datasets: [{ label: 'Frecuencia', data: [], backgroundColor: colors.paretoBackground, borderColor: colors.paretoBorder, borderWidth: 1, yAxisID: 'y', order: 2 },
                { label: 'Porcentaje acumulado (%)', data: [], type: 'line', backgroundColor: 'transparent', borderColor: '#ff6384', borderWidth: 2, fill: false, tension: 0.1, pointRadius: 4, pointBackgroundColor: '#ff6384', yAxisID: 'y1', order: 1 }] },
        options: { responsive: true, scales: { y: { beginAtZero: true, title: { display: true, text: 'Frecuencia', color: colors.textColor }, ticks: { color: colors.textColor }, grid: { color: colors.gridColor } }, y1: { position: 'right', beginAtZero: true, max: 100, title: { display: true, text: 'Porcentaje acumulado (%)', color: colors.textColor }, ticks: { color: colors.textColor, callback: value => value + '%' }, grid: { drawOnChartArea: false } }, x: { ticks: { color: colors.textColor }, grid: { color: colors.gridColor } } }, plugins: { legend: { labels: { color: colors.textColor } } } }
    });

    bathtubChart = new Chart(bathtubCanvas, {
        type: 'line',
        data: { labels: [], datasets: [{ label: 'Tasa de fallas (fallas/año)', data: [], backgroundColor: colors.bathtubBackground, borderColor: colors.bathtubBorder, borderWidth: 2, fill: true, tension: 0.3 }] },
        options: { responsive: true, scales: { y: { ticks: { color: colors.textColor }, grid: { color: colors.gridColor } }, x: { ticks: { color: colors.textColor }, grid: { color: colors.gridColor } } }, plugins: { legend: { labels: { color: colors.textColor } } } }
    });

    chartsInitialized = true;
}

// ========== ACTUALIZAR TEMA DE GRÁFICOS ==========
function updateChartsTheme() {
    if (!chartsInitialized) return;
    const colors = getColorPalette();
    const update = (chart, bg, border, text) => {
        if (!chart) return;
        chart.data.datasets[0].backgroundColor = bg;
        chart.data.datasets[0].borderColor = border;
        if (chart.data.datasets[1] && chart.data.datasets[1].label?.includes('Objetivo')) chart.data.datasets[1].borderColor = colors.targetLineColor;
        if (chart.options.plugins?.legend?.labels) chart.options.plugins.legend.labels.color = text;
        ['x','y','y1'].forEach(ax => {
            if (chart.options.scales?.[ax]?.ticks) chart.options.scales[ax].ticks.color = text;
            if (chart.options.scales?.[ax]?.title) chart.options.scales[ax].title.color = text;
            if (chart.options.scales?.[ax]?.grid && ax !== 'y1') chart.options.scales[ax].grid.color = colors.gridColor;
        });
        chart.update();
    };
    update(mtbfChart, colors.barBackground, colors.barBorder, colors.textColor);
    update(availabilityChart, colors.availBackground, colors.availBorder, colors.textColor);
    update(healthChart, colors.healthBackground, colors.healthBorder, colors.textColor);
    update(paretoChart, colors.paretoBackground, colors.paretoBorder, colors.textColor);
    update(bathtubChart, colors.bathtubBackground, colors.bathtubBorder, colors.textColor);
}

// ========== FUNCIONES DE ACTUALIZACIÓN DE UI ==========
function updateFleetStatus(data) {
    const statusDiv = document.getElementById('fleetStatus');
    const statusText = document.getElementById('fleetStatusText');
    if (!statusText) return;
    if (!data || data.length === 0) {
        statusText.innerText = 'No hay datos de equipos';
        statusDiv?.classList.remove('alert-success', 'alert-warning', 'alert-danger');
        statusDiv?.classList.add('alert-secondary');
        return;
    }
    const totalEquipos = data.length;
    const equiposCriticos = data.filter(e => e.health_score < 50).length;
    const equiposObservacion = data.filter(e => e.health_score >= 50 && e.health_score < 70).length;
    const equiposSaludables = data.filter(e => e.health_score >= 70).length;
    const porcentajeSaludable = totalEquipos > 0 ? (equiposSaludables / totalEquipos * 100).toFixed(0) : 0;
    statusText.innerHTML = `${porcentajeSaludable}% de los equipos saludables | 🟢 Saludables: ${equiposSaludables} | 🟡 En observación: ${equiposObservacion} | 🔴 Críticos: ${equiposCriticos}`;
    statusDiv?.classList.remove('alert-success', 'alert-warning', 'alert-danger');
    if (equiposCriticos > 0) statusDiv?.classList.add('alert-danger');
    else if (equiposObservacion > 2) statusDiv?.classList.add('alert-warning');
    else statusDiv?.classList.add('alert-success');
}

function updateRankings(data) {
    if (!data || data.length === 0) return;
    const sorted = [...data].sort((a, b) => b.health_score - a.health_score);
    const top5 = sorted.slice(0, 5);
    const worst5 = sorted.slice(-5).reverse();
    const topBody = document.getElementById('topEquipmentsBody');
    const worstBody = document.getElementById('worstEquipmentsBody');
    const criticalBody = document.getElementById('criticalEquipmentsBody');
    if (topBody) {
        topBody.innerHTML = top5.map(e => `<tr><td><strong>${e.code}</strong></td><td>${e.health_score} pts<\/td></tr>`).join('');
        if (top5.length === 0) topBody.innerHTML = '<tr><td colspan="2" class="text-center text-muted">No hay datos<\/td></tr>';
    }
    if (worstBody) {
        worstBody.innerHTML = worst5.map(e => `<tr><td><strong>${e.code}</strong></td><td class="text-danger">${e.health_score} pts<\/td></tr>`).join('');
        if (worst5.length === 0) worstBody.innerHTML = '<tr><td colspan="2" class="text-center text-muted">No hay datos<\/td></tr>';
    }
    if (criticalBody) {
        const critical = data.filter(e => e.health_score < 50);
        if (critical.length > 0) {
            criticalBody.innerHTML = critical.map(e => `<tr><td><strong>${e.code}</strong></td><td class="text-danger">${e.health_score} pts<\/td><td>${e.mtbf || 0} h<\/td><td>${e.availability || 0}%<\/td></tr>`).join('');
        } else {
            criticalBody.innerHTML = '<tr><td colspan="4" class="text-center text-success">✓ No hay equipos críticos<\/td></tr>';
        }
    }
}

function updateActiveFiltersUI() {
    const eqSelect = document.getElementById('equipmentSelect');
    const filterSpan = document.querySelector('#activeFilters span');
    if (filterSpan) {
        const equipText = eqSelect?.selectedOptions[0]?.text || 'Todos los equipos';
        let periodText = '';
        switch (selectedPeriod) {
            case '12m': periodText = 'Últimos 12 meses'; break;
            case '6m': periodText = 'Últimos 6 meses'; break;
            case '90d': periodText = 'Últimos 90 días'; break;
            default: periodText = 'Todo el historial';
        }
        filterSpan.innerHTML = `${equipText} | ${periodText}`;
    }
}

function generateInsights(data, avgMtbf, prevAvgMtbf, avgAvail, prevAvgAvail, filtered, paretoTypes) {
    const container = document.getElementById('insightsContainer');
    if (!container) return;
    let insights = [];
    if (prevAvgMtbf && avgMtbf) {
        const mtbfChange = ((avgMtbf - prevAvgMtbf) / prevAvgMtbf * 100).toFixed(1);
        if (mtbfChange > 5) insights.push(`📈 El MTBF mejoró un ${mtbfChange}% respecto al período anterior.`);
        else if (mtbfChange < -5) insights.push(`📉 El MTBF empeoró un ${Math.abs(mtbfChange)}% respecto al período anterior.`);
        else insights.push(`➡️ El MTBF se mantiene estable respecto al período anterior.`);
    }
    if (prevAvgAvail && avgAvail) {
        const availChange = ((avgAvail - prevAvgAvail) / prevAvgAvail * 100).toFixed(1);
        if (availChange > 1) insights.push(`📈 La disponibilidad mejoró un ${availChange}%.`);
        else if (availChange < -1) insights.push(`📉 La disponibilidad empeoró un ${Math.abs(availChange)}%.`);
    }
    if (paretoTypes && paretoTypes.length > 0) {
        const topFallas = paretoTypes.slice(0, 2).map(p => p.tipo).join(', ');
        insights.push(`⚠️ El 80% de las fallas se concentran en: ${topFallas}.`);
    }
    if (filtered && filtered.length > 0) {
        const worstEquipment = filtered.reduce((prev, curr) => (curr.health_score < prev.health_score) ? curr : prev, filtered[0]);
        if (worstEquipment) insights.push(`🔴 El equipo con peor salud es ${worstEquipment.code} (Health Score: ${worstEquipment.health_score}).`);
    }
    if (insights.length === 0) insights.push('No hay suficientes datos para generar insights automáticos.');
    container.innerHTML = `<ul class="mb-0">${insights.map(i => `<li>${i}</li>`).join('')}</ul>`;
}

function updateAIBtnVisibility() {
    const aiBtn = document.getElementById('aiAnalysisBtn');
    if (aiBtn) aiBtn.style.display = (selectedEquipment && selectedEquipment !== '') ? 'inline-block' : 'none';
}

function updateActiveFiltersFromSelectors() {
    const eqSelect = document.getElementById('equipmentSelect');
    const periodSelect = document.getElementById('periodSelect');
    selectedEquipment = eqSelect?.value || '';
    selectedPeriod = periodSelect?.value || 'all';
    updateActiveFiltersUI();
}

// ========== EXPORTAR A EXCEL ==========
function exportToExcel() {
    if (!currentFullData.length) {
        alert('No hay datos para exportar');
        return;
    }
    const headers = ['Equipo', 'MTBF (h)', 'MTTR (h)', 'Disponibilidad (%)', 'Health Score', 'Fallas/año', 'Total Downtime (h)'];
    const rows = currentFullData.map(d => [d.code, d.mtbf, d.mttr, d.availability, d.health_score, d.failures_per_year, d.total_downtime]);
    const csvContent = [headers, ...rows].map(row => row.join(',')).join('\n');
    const blob = new Blob(["\uFEFF" + csvContent], { type: 'text/csv;charset=utf-8;' });
    const link = document.createElement('a');
    const url = URL.createObjectURL(blob);
    link.href = url;
    link.setAttribute('download', `dashboard_ram_${new Date().toISOString().slice(0,19)}.csv`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
}

// ========== ANÁLISIS CON IA ==========
async function showAIAnalysis() {
    if (!selectedEquipment) {
        alert('Primero selecciona un equipo específico');
        return;
    }
    const modal = new bootstrap.Modal(document.getElementById('aiAnalysisModal'));
    const content = document.getElementById('aiAnalysisContent');
    const equipmentNameSpan = document.getElementById('aiModalEquipmentName');
    if (equipmentNameSpan) {
        const eqSelect = document.getElementById('equipmentSelect');
        equipmentNameSpan.innerText = eqSelect?.selectedOptions[0]?.text || 'Equipo';
    }
    if (content) {
        content.innerHTML = '<div class="text-center py-5"><i class="fas fa-spinner fa-spin fa-2x mb-2"></i><p>Generando análisis con IA...<br><small class="text-muted">Esto puede tomar entre 15 y 45 segundos.</small></p></div>';
    }
    modal.show();
    try {
        const response = await fetch(`/ram-dashboard/ai-analysis/${selectedEquipment}`);
        const data = await response.json();
        if (data.error) {
            content.innerHTML = `<div class="alert alert-danger">${data.error}</div>`;
        } else {
            let formatted = data.analysis.replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>').replace(/### (.*?)\n/g, '<h5>$1</h5>').replace(/## (.*?)\n/g, '<h4>$1</h4>').replace(/\n/g, '<br>');
            content.innerHTML = `<div class="analysis-content">${formatted}</div>`;
        }
    } catch (err) {
        content.innerHTML = `<div class="alert alert-danger">Error: ${err.message}<br>Verifica que Ollama esté ejecutándose.</div>`;
    }
}

// ========== CORAZÓN FLOTANTE - FUNCIONES ==========

// Función principal para actualizar el corazón flotante
function updateFloatingHeart(healthScore, equipmentName) {
    const heart = document.getElementById('floatingAnimatedHeart');
    const tooltipEquip = document.getElementById('floatingHeartEquipment');
    const tooltipStatus = document.getElementById('floatingHeartStatus');
    const progressBar = document.getElementById('floatingHeartProgress');
    const badge = document.getElementById('heartBadge');

    if (!heart) {
        console.warn('Elementos del corazón flotante no encontrados');
        return;
    }

    if (healthScore === undefined || healthScore === null) {
        // Estado sin datos
        heart.className = 'fas fa-heart heartbeat-none';
        heart.style.color = '#95a5a6';
        if (tooltipEquip) tooltipEquip.innerText = equipmentName || 'Sin equipo';
        if (tooltipStatus) tooltipStatus.innerText = 'Health Score: --';
        if (progressBar) progressBar.style.width = '0%';
        if (badge) badge.innerText = '?';
        return;
    }

    // Actualizar tooltip
    if (tooltipEquip) tooltipEquip.innerText = equipmentName || 'Equipo';
    if (tooltipStatus) tooltipStatus.innerText = `Health Score: ${healthScore}`;
    if (progressBar) progressBar.style.width = Math.min(100, Math.max(0, healthScore)) + '%';
    if (badge) badge.innerText = healthScore;

    // Configurar según el nivel de salud
    if (healthScore >= 80) {
        // Excelente - Latido lento, color verde
        heart.className = 'fas fa-heart heartbeat-slow-floating';
        heart.style.color = '#2ecc71';
        if (progressBar) progressBar.style.backgroundColor = '#2ecc71';
    }
    else if (healthScore >= 50) {
        // Moderado - Latido medio, color naranja
        heart.className = 'fas fa-heart heartbeat-medium-floating';
        heart.style.color = '#f39c12';
        if (progressBar) progressBar.style.backgroundColor = '#f39c12';
    }
    else {
        // Crítico - Latido rápido, color rojo
        heart.className = 'fas fa-heart heartbeat-fast-floating';
        heart.style.color = '#e74c3c';
        if (progressBar) progressBar.style.backgroundColor = '#e74c3c';
    }
}

// Función para sincronizar el corazón con el equipo seleccionado
async function syncFloatingHeart() {
    const select = document.getElementById('equipmentSelect');
    if (!select) return;

    const equipmentId = select.value;
    const equipmentName = select.options[select.selectedIndex]?.text || 'Ningún equipo';

    if (!equipmentId) {
        updateFloatingHeart(null, 'Seleccione un equipo');
        return;
    }

    // Mostrar estado de carga
    const heart = document.getElementById('floatingAnimatedHeart');
    if (heart) {
        heart.className = 'fas fa-heartbeat';
        heart.style.color = '#3498db';
    }

    try {
        // Intentar usar caché primero
        if (window.equipmentsHealthCache && window.equipmentsHealthCache[equipmentId]) {
            const cached = window.equipmentsHealthCache[equipmentId];
            updateFloatingHeart(cached.health_score, equipmentName);
            return;
        }

        // Si no hay caché, hacer fetch
        let url = `/ram-dashboard/equipment/${equipmentId}`;
        if (selectedPeriod && selectedPeriod !== 'all') {
            url += `?period=${selectedPeriod}`;
        }

        const response = await fetch(url);
        if (!response.ok) throw new Error('Error al obtener datos');

        const data = await response.json();

        if (data && data.equipment) {
            const healthScore = data.equipment.health_score || 60;
            updateFloatingHeart(healthScore, equipmentName);

            // Guardar en caché
            if (!window.equipmentsHealthCache) window.equipmentsHealthCache = {};
            window.equipmentsHealthCache[equipmentId] = {
                health_score: healthScore,
                name: equipmentName
            };
        } else {
            updateFloatingHeart(null, equipmentName);
        }
    } catch (error) {
        console.error('Error actualizando corazón flotante:', error);
        updateFloatingHeart(null, equipmentName);
    }
}

// Configuración del corazón flotante arrastrable
// Configuración del corazón flotante arrastrable
class DraggableFloatingHeart {
    constructor() {
        this.heart = document.getElementById('floatingHeartIcon');
        this.isDragging = false;
        this.dragOffset = { x: 0, y: 0 };
        this.position = { x: 0, y: 0 };
        this.hasMoved = false; // Mover aquí como propiedad de la clase

        if (this.heart) {
            console.log('Corazón encontrado, inicializando arrastre...'); // Debug
            this.loadPosition(); // Cargar posición guardada
            this.initEvents();
            this.makeDraggable();
        } else {
            console.error('No se encontró el elemento floatingHeartIcon');
        }
    }

    // Cargar posición guardada en localStorage
    loadPosition() {
        const savedPosition = localStorage.getItem('floatingHeartPosition');
        if (savedPosition) {
            try {
                const pos = JSON.parse(savedPosition);
                this.position = pos;
                this.heart.style.position = 'fixed';
                this.heart.style.left = `${pos.x}px`;
                this.heart.style.top = `${pos.y}px`;
                this.heart.style.right = 'auto';
                this.heart.style.bottom = 'auto';
                this.heart.style.cursor = 'grab';
                console.log('Posición cargada:', this.position); // Debug
            } catch (e) {
                console.warn('Error al cargar posición:', e);
                this.setDefaultPosition();
            }
        } else {
            this.setDefaultPosition();
        }
    }

    // Posición por defecto (esquina inferior derecha)
    setDefaultPosition() {
        this.position = {
            x: window.innerWidth - 80,
            y: window.innerHeight - 80
        };
        this.heart.style.position = 'fixed';
        this.heart.style.left = `${this.position.x}px`;
        this.heart.style.top = `${this.position.y}px`;
        this.heart.style.right = 'auto';
        this.heart.style.bottom = 'auto';
        this.heart.style.cursor = 'grab';
        this.savePosition();
        console.log('Posición por defecto establecida:', this.position); // Debug
    }

    // Guardar posición en localStorage
    savePosition() {
        localStorage.setItem('floatingHeartPosition', JSON.stringify(this.position));
    }

    // Inicializar eventos de arrastre
    makeDraggable() {
        // Prevenir selección de texto mientras se arrastra
        this.heart.addEventListener('dragstart', (e) => {
            e.preventDefault();
            return false;
        });

        // Mouse down - comenzar arrastre
        this.heart.addEventListener('mousedown', this.startDrag.bind(this));

        // Click handler separado
        this.heart.addEventListener('click', (e) => {
            // Solo ejecutar si no hubo movimiento de arrastre
            if (!this.hasMoved) {
                this.handleHeartClick();
            }
            // Resetear el flag después del click
            setTimeout(() => {
                this.hasMoved = false;
            }, 100);
        });
    }

    startDrag(e) {
        // Solo arrastrar con click izquierdo
        if (e.button !== 0) return;

        e.preventDefault();
        e.stopPropagation();

        this.isDragging = true;
        this.hasMoved = false;

        // Calcular offset del mouse respecto al elemento
        const rect = this.heart.getBoundingClientRect();
        this.dragOffset.x = e.clientX - rect.left;
        this.dragOffset.y = e.clientY - rect.top;

        // Cambiar cursor durante el arrastre
        this.heart.style.cursor = 'grabbing';
        this.heart.style.transition = 'none';

        // Prevenir selección de texto
        document.body.style.userSelect = 'none';

        // Agregar event listeners globales (usando bind con bind para mantener el contexto)
        this.onDragBound = this.onDrag.bind(this);
        this.stopDragBound = this.stopDrag.bind(this);

        document.addEventListener('mousemove', this.onDragBound);
        document.addEventListener('mouseup', this.stopDragBound);

        console.log('Inicio arrastre'); // Debug
    }

    onDrag(e) {
        if (!this.isDragging) return;

        // Marcar que hubo movimiento
        this.hasMoved = true;

        // Calcular nueva posición
        let newX = e.clientX - this.dragOffset.x;
        let newY = e.clientY - this.dragOffset.y;

        // Limitar dentro de los bordes de la ventana
        const heartWidth = this.heart.offsetWidth;
        const heartHeight = this.heart.offsetHeight;

        newX = Math.max(10, Math.min(newX, window.innerWidth - heartWidth - 10));
        newY = Math.max(10, Math.min(newY, window.innerHeight - heartHeight - 10));

        // Aplicar nueva posición
        this.heart.style.left = `${newX}px`;
        this.heart.style.top = `${newY}px`;

        // Actualizar posición actual
        this.position = { x: newX, y: newY };
    }

    stopDrag() {
        if (!this.isDragging) return;

        this.isDragging = false;

        // Restaurar cursor
        this.heart.style.cursor = 'grab';
        this.heart.style.transition = '';

        // Restaurar selección de texto
        document.body.style.userSelect = '';

        // Guardar posición final SOLO si hubo movimiento
        if (this.hasMoved) {
            this.savePosition();
            console.log('Posición guardada:', this.position); // Debug
        }

        // Remover event listeners globales
        document.removeEventListener('mousemove', this.onDragBound);
        document.removeEventListener('mouseup', this.stopDragBound);

        // No resetear hasMoved aquí, se reseteará en el próximo click
    }

    // Manejar el click normal del corazón
    handleHeartClick() {
        console.log('Click en corazón'); // Debug

        const equipmentSelect = document.getElementById('equipmentSelect');
        const equipmentId = equipmentSelect?.value;

        if (!equipmentId) {
            this.showAlert('Selecciona un equipo primero', 'warning');
            return;
        }

        const detailSection = document.getElementById('failuresTable');
        if (!detailSection) return;

        // Scroll con offset
        const offset = 80;
        const elementPosition = detailSection.getBoundingClientRect().top;
        const offsetPosition = elementPosition + window.pageYOffset - offset;

        window.scrollTo({
            top: offsetPosition,
            behavior: 'smooth'
        });

        this.highlightElement(detailSection);
    }

    // Mostrar alerta temporal
    showAlert(message, type = 'warning') {
        const alert = document.createElement('div');
        alert.className = `alert alert-${type} position-fixed top-50 start-50 translate-middle shadow-lg`;
        alert.style.zIndex = '1060';
        alert.style.minWidth = '250px';
        alert.style.textAlign = 'center';
        alert.style.zIndex = '9999';
        alert.innerHTML = `<i class="fas fa-info-circle me-2"></i> ${message}`;

        document.body.appendChild(alert);

        alert.style.opacity = '0';
        alert.style.transform = 'translate(-50%, -50%) scale(0.9)';
        alert.style.transition = 'all 0.2s ease';

        setTimeout(() => {
            alert.style.opacity = '1';
            alert.style.transform = 'translate(-50%, -50%) scale(1)';
        }, 10);

        setTimeout(() => {
            alert.style.opacity = '0';
            alert.style.transform = 'translate(-50%, -50%) scale(0.9)';
            setTimeout(() => alert.remove(), 200);
        }, 2000);
    }

    // Resaltar elemento
    highlightElement(element) {
        const originalBackground = element.style.backgroundColor;
        element.style.transition = 'background-color 0.3s ease';
        element.style.backgroundColor = '#fff3cd';

        setTimeout(() => {
            element.style.backgroundColor = originalBackground;
        }, 1500);
    }

    // Inicializar eventos adicionales
    initEvents() {
        // Recalcular posición si cambia el tamaño de la ventana
        window.addEventListener('resize', () => {
            const heartWidth = this.heart.offsetWidth;
            const heartHeight = this.heart.offsetHeight;

            let newX = Math.min(this.position.x, window.innerWidth - heartWidth - 10);
            let newY = Math.min(this.position.y, window.innerHeight - heartHeight - 10);

            if (newX !== this.position.x || newY !== this.position.y) {
                this.position = { x: newX, y: newY };
                this.heart.style.left = `${newX}px`;
                this.heart.style.top = `${newY}px`;
                this.savePosition();
            }
        });

        // Estilos adicionales para mejor UX
        this.heart.style.transition = 'transform 0.1s ease';
        this.heart.style.zIndex = '1050';

        // Asegurar que el corazón sea clickeable/arrastrable
        this.heart.style.userSelect = 'none';
        this.heart.style.webkitUserSelect = 'none';

        // Efecto hover
        this.heart.addEventListener('mouseenter', () => {
            if (!this.isDragging) {
                this.heart.style.transform = 'scale(1.1)';
            }
        });

        this.heart.addEventListener('mouseleave', () => {
            if (!this.isDragging) {
                this.heart.style.transform = 'scale(1)';
            }
        });

        console.log('Eventos del corazón inicializados'); // Debug
    }
}

// Inicializar cuando el DOM esté listo
document.addEventListener('DOMContentLoaded', () => {
    window.draggableHeart = new DraggableFloatingHeart();
});

// Si necesitas la función syncFloatingHeart para otros propósitos
function syncFloatingHeart() {
    // Tu lógica de sincronización existente
    console.log('Sincronizando corazón flotante...');
}

// ========== CARGAR DATOS PRINCIPALES ==========
async function loadData() {
    const loadingMsg = document.getElementById('loadingMessage');
    const errorMsg = document.getElementById('errorMessage');
    const noDataMsg = document.getElementById('noDataMessage');
    const kpiCards = document.getElementById('kpiCards');
    if (loadingMsg) loadingMsg.style.display = 'block';
    if (errorMsg) errorMsg.style.display = 'none';
    if (noDataMsg) noDataMsg.style.display = 'none';
    if (kpiCards) kpiCards.style.opacity = '0.5';

    try {
        let url = '/ram-dashboard/data';
        if (selectedPeriod !== 'all') url += `?period=${selectedPeriod}`;
        const response = await fetch(url);
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const data = await response.json();
        currentFullData = data;

        if (!data || data.length === 0) {
            if (loadingMsg) loadingMsg.style.display = 'none';
            if (noDataMsg) noDataMsg.style.display = 'block';
            if (kpiCards) kpiCards.style.opacity = '1';
            return;
        }

        // Cachear datos de salud para el corazón flotante
        if (data && data.length > 0) {
            if (!window.equipmentsHealthCache) window.equipmentsHealthCache = {};
            data.forEach(eq => {
                window.equipmentsHealthCache[eq.equipment_id] = {
                    health_score: eq.health_score,
                    name: eq.code,
                    mtbf: eq.mtbf,
                    availability: eq.availability
                };
            });

            // Actualizar corazón flotante si hay un equipo seleccionado
            const selectedEqId = document.getElementById('equipmentSelect')?.value;
            if (selectedEqId && window.equipmentsHealthCache[selectedEqId]) {
                const cached = window.equipmentsHealthCache[selectedEqId];
                const eqName = document.getElementById('equipmentSelect')?.selectedOptions[0]?.text || cached.name;
                updateFloatingHeart(cached.health_score, eqName);
            }
        }

        let filtered = data;
        if (selectedEquipment) filtered = data.filter(d => d.equipment_id == selectedEquipment);

        // Cálculo de promedios
        let currentMtbfSum = 0, prevMtbfSum = 0, mtbfCount = 0;
        let currentAvailSum = 0, prevAvailSum = 0, availCount = 0;
        let currentHealthSum = 0, prevHealthSum = 0, healthCount = 0;

        filtered.forEach(d => {
            if (d.mtbf && typeof d.mtbf === 'number') { currentMtbfSum += d.mtbf; mtbfCount++; }
            if (d.mtbf_prev && typeof d.mtbf_prev === 'number') prevMtbfSum += d.mtbf_prev;
            if (d.availability && typeof d.availability === 'number') { currentAvailSum += d.availability; availCount++; }
            if (d.availability_prev && typeof d.availability_prev === 'number') prevAvailSum += d.availability_prev;
            if (d.health_score && typeof d.health_score === 'number') { currentHealthSum += d.health_score; healthCount++; }
            if (d.health_prev && typeof d.health_prev === 'number') prevHealthSum += d.health_prev;
        });

        const avgMtbf = mtbfCount > 0 ? currentMtbfSum / mtbfCount : 0;
        const avgAvail = availCount > 0 ? currentAvailSum / availCount : 0;
        const avgHealth = healthCount > 0 ? currentHealthSum / healthCount : 0;

        const hasPrevMtbf = prevMtbfSum > 0 && mtbfCount > 0;
        const hasPrevAvail = prevAvailSum > 0 && availCount > 0;
        const hasPrevHealth = prevHealthSum > 0 && healthCount > 0;

        const prevAvgMtbf = hasPrevMtbf ? prevMtbfSum / mtbfCount : null;
        const prevAvgAvail = hasPrevAvail ? prevAvailSum / availCount : null;
        const prevAvgHealth = hasPrevHealth ? prevHealthSum / healthCount : null;

        const mtbfChange = (hasPrevMtbf && prevAvgMtbf > 0) ? ((avgMtbf - prevAvgMtbf) / prevAvgMtbf * 100).toFixed(1) : 0;
        const availChange = (hasPrevAvail && prevAvgAvail > 0) ? ((avgAvail - prevAvgAvail) / prevAvgAvail * 100).toFixed(1) : 0;
        const healthChange = (hasPrevHealth && prevAvgHealth > 0) ? ((avgHealth - prevAvgHealth) / prevAvgHealth * 100).toFixed(1) : 0;

        // Actualizar KPIs
        const avgMtbfEl = document.getElementById('avgMtbf');
        const mtbfTrendEl = document.getElementById('mtbfTrend');
        if (avgMtbfEl) avgMtbfEl.innerText = avgMtbf.toFixed(0) + ' h';
        if (mtbfTrendEl) {
            mtbfTrendEl.innerHTML = (hasPrevMtbf && avgMtbf > 0) ? (avgMtbf >= prevAvgMtbf ? `<span class="text-success"><i class="fas fa-arrow-up"></i> +${mtbfChange}%</span>` : `<span class="text-danger"><i class="fas fa-arrow-down"></i> ${mtbfChange}%</span>`) : '<span class="text-muted">Sin datos previos</span>';
        }

        const avgAvailEl = document.getElementById('avgAvailability');
        const availTrendEl = document.getElementById('availTrend');
        if (avgAvailEl) avgAvailEl.innerText = avgAvail.toFixed(1) + '%';
        if (availTrendEl) {
            availTrendEl.innerHTML = (hasPrevAvail && avgAvail > 0) ? (avgAvail >= prevAvgAvail ? `<span class="text-success"><i class="fas fa-arrow-up"></i> +${availChange}%</span>` : `<span class="text-danger"><i class="fas fa-arrow-down"></i> ${availChange}%</span>`) : '<span class="text-muted">Sin datos previos</span>';
        }

        const avgHealthEl = document.getElementById('avgHealth');
        const healthTrendEl = document.getElementById('healthTrend');
        if (avgHealthEl) avgHealthEl.innerText = avgHealth.toFixed(0);
        if (healthTrendEl) {
            healthTrendEl.innerHTML = (hasPrevHealth && avgHealth > 0) ? (avgHealth >= prevAvgHealth ? `<span class="text-success"><i class="fas fa-arrow-up"></i> +${healthChange}%</span>` : `<span class="text-danger"><i class="fas fa-arrow-down"></i> ${healthChange}%</span>`) : '<span class="text-muted">Sin datos previos</span>';
        }

        const avgMttrEl = document.getElementById('avgMttr');
        if (avgMttrEl) {
            const mttrSum = filtered.reduce((a, d) => a + (d.mttr || 0), 0);
            const mttrCount = filtered.filter(d => d.mttr).length;
            avgMttrEl.innerText = (mttrCount > 0 ? (mttrSum / mttrCount).toFixed(1) : '0') + ' h';
        }

        // Semaforización
        const kpiAvailabilityCard = document.getElementById('kpiAvailabilityCard');
        if (kpiAvailabilityCard) {
            kpiAvailabilityCard.classList.remove('kpi-good', 'kpi-warning', 'kpi-critical');
            if (avgAvail >= 95) kpiAvailabilityCard.classList.add('kpi-good');
            else if (avgAvail >= 90) kpiAvailabilityCard.classList.add('kpi-warning');
            else kpiAvailabilityCard.classList.add('kpi-critical');
        }
        const kpiMtbfCard = document.getElementById('kpiMtbfCard');
        if (kpiMtbfCard) {
            kpiMtbfCard.classList.remove('kpi-good', 'kpi-warning', 'kpi-critical');
            if (avgMtbf >= MTBF_TARGET) kpiMtbfCard.classList.add('kpi-good');
            else if (avgMtbf >= MTBF_TARGET * 0.7) kpiMtbfCard.classList.add('kpi-warning');
            else kpiMtbfCard.classList.add('kpi-critical');
        }
        const kpiHealthCard = document.getElementById('kpiHealthCard');
        if (kpiHealthCard) {
            kpiHealthCard.classList.remove('kpi-good', 'kpi-warning', 'kpi-critical');
            if (avgHealth >= 70) kpiHealthCard.classList.add('kpi-good');
            else if (avgHealth >= 50) kpiHealthCard.classList.add('kpi-warning');
            else kpiHealthCard.classList.add('kpi-critical');
        }

        // Ordenar gráficos
        const orderedMtbf = [...filtered].sort((a, b) => b.mtbf - a.mtbf);
        const orderedAvail = [...filtered].sort((a, b) => b.availability - a.availability);
        const orderedHealth = [...filtered].sort((a, b) => b.health_score - a.health_score);

        if (mtbfChart) {
            mtbfChart.data.labels = orderedMtbf.map(d => d.code);
            mtbfChart.data.datasets[0].data = orderedMtbf.map(d => d.mtbf);
            mtbfChart.data.datasets[1].data = orderedMtbf.map(() => MTBF_TARGET);
            mtbfChart.update();
        }
        if (availabilityChart) {
            availabilityChart.data.labels = orderedAvail.map(d => d.code);
            availabilityChart.data.datasets[0].data = orderedAvail.map(d => d.availability);
            availabilityChart.data.datasets[1].data = orderedAvail.map(() => AVAILABILITY_TARGET);
            availabilityChart.update();
        }
        if (healthChart) {
            healthChart.data.labels = orderedHealth.map(d => d.code);
            healthChart.data.datasets[0].data = orderedHealth.map(d => d.health_score);
            healthChart.update();
        }

        // Detalle y curva de bañera
        if (selectedEquipment && filtered.length === 1) {
            await loadEquipmentDetail(selectedEquipment);
            await loadBathtub(selectedEquipment);
        } else {
            if (paretoChart) {
                paretoChart.data.labels = [];
                paretoChart.data.datasets[0].data = [];
                paretoChart.data.datasets[1].data = [];
                paretoChart.update();
            }
            if (bathtubChart) {
                bathtubChart.data.labels = [];
                bathtubChart.data.datasets[0].data = [];
                bathtubChart.update();
            }
            const tbody = document.querySelector('#failuresTable tbody');
            if (tbody) tbody.innerHTML = '<tr><td colspan="6" class="text-center text-muted">Seleccione un equipo para ver su historial<\/td></tr>';
        }

        updateFleetStatus(data);
        updateRankings(data);

        let paretoTypes = null;
        if (selectedEquipment && filtered.length === 1) {
            try {
                const resp = await fetch(`/ram-dashboard/equipment/${selectedEquipment}${selectedPeriod !== 'all' ? `?period=${selectedPeriod}` : ''}`);
                const eqData = await resp.json();
                if (eqData && eqData.pareto_failure_types) paretoTypes = eqData.pareto_failure_types;
            } catch (e) { console.warn(e); }
        }
        generateInsights(data, avgMtbf, prevAvgMtbf, avgAvail, prevAvgAvail, filtered, paretoTypes);
        updateActiveFiltersUI();

        const lastUpdateEl = document.getElementById('lastUpdate');
        if (lastUpdateEl) lastUpdateEl.innerText = new Date().toLocaleTimeString();
        if (loadingMsg) loadingMsg.style.display = 'none';
        if (kpiCards) kpiCards.style.opacity = '1';
    } catch (err) {
        console.error('Error cargando datos:', err);
        if (loadingMsg) loadingMsg.style.display = 'none';
        if (errorMsg) errorMsg.style.display = 'block';
        if (kpiCards) kpiCards.style.opacity = '1';
        setTimeout(() => { if (errorMsg) errorMsg.style.display = 'none'; }, 5000);
    }
    updateAIBtnVisibility();
}

// ========== CARGAR DETALLE DEL EQUIPO ==========
async function loadEquipmentDetail(equipmentId) {
    try {
        let url = `/ram-dashboard/equipment/${equipmentId}`;
        if (selectedPeriod !== 'all') url += `?period=${selectedPeriod}`;
        const response = await fetch(url);
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const data = await response.json();
        if (data.error) return;

        if (paretoChart && data.pareto_failure_types && data.pareto_failure_types.length) {
            const labels = data.pareto_failure_types.map(p => p.tipo);
            const frequencies = data.pareto_failure_types.map(p => p.count);
            const cumulative = data.pareto_failure_types.map(p => p.porcentaje_acumulado);
            paretoChart.data.labels = labels;
            paretoChart.data.datasets[0].data = frequencies;
            paretoChart.data.datasets[1].data = cumulative;
            paretoChart.update();
        } else if (paretoChart) {
            paretoChart.data.labels = [];
            paretoChart.data.datasets[0].data = [];
            paretoChart.data.datasets[1].data = [];
            paretoChart.update();
        }

        const tbody = document.querySelector('#failuresTable tbody');
        if (tbody) {
            tbody.innerHTML = '';
            if (data.timeline && data.timeline.length) {
                data.timeline.slice(0, 20).forEach(f => {
                    const row = tbody.insertRow();
                    row.insertCell(0).innerText = data.equipment.code;
                    row.insertCell(1).innerText = f.order_number;
                    row.insertCell(2).innerText = new Date(f.date).toLocaleString();
                    row.insertCell(3).innerText = f.failure_type || '-';
                    row.insertCell(4).innerText = f.downtime + ' h';
                    const btn = document.createElement('a');
                    btn.href = `/work-orders/${f.order_id}`;
                    btn.className = 'btn btn-sm btn-outline-info';
                    btn.innerHTML = '<i class="fas fa-eye"></i>';
                    row.insertCell(5).appendChild(btn);
                });
            } else {
                tbody.innerHTML = '<td><td colspan="6" class="text-center text-muted">No hay fallas registradas para este equipo<\/td></tr>';
            }
        }
    } catch (err) {
        console.error('Error cargando detalle:', err);
    }
}

// ========== CARGAR CURVA DE BAÑERA ==========
async function loadBathtub(equipmentId) {
    try {
        const response = await fetch(`/ram-dashboard/bathtub/${equipmentId}`);
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const data = await response.json();
        if (data.error) return;
        if (bathtubChart && data.periods && data.periods.length) {
            bathtubChart.data.labels = data.periods;
            bathtubChart.data.datasets[0].data = data.failure_rates;
            bathtubChart.update();
        }
    } catch (err) {
        console.error('Error cargando curva de bañera:', err);
    }
}

// ========== TEMAS Y PERSISTENCIA ==========
function applyTheme(theme) {
    if (theme === 'dark') {
        document.body.classList.add('dark-mode');
        darkMode = true;
    } else {
        document.body.classList.remove('dark-mode');
        darkMode = false;
    }
    if (chartsInitialized) updateChartsTheme();
    localStorage.setItem('ram_theme', theme);
}

function initTheme() {
    const savedTheme = localStorage.getItem('ram_theme');
    const prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
    const themeSwitch = document.getElementById('themeSwitch');
    if (savedTheme === 'dark' || (!savedTheme && prefersDark)) {
        applyTheme('dark');
        if (themeSwitch) themeSwitch.checked = true;
    } else {
        applyTheme('light');
        if (themeSwitch) themeSwitch.checked = false;
    }
    if (themeSwitch) {
        themeSwitch.addEventListener('change', (e) => { applyTheme(e.target.checked ? 'dark' : 'light'); });
    }
}

// ========== AUTO REFRESH ==========
function toggleAutoRefresh() {
    autoRefreshEnabled = !autoRefreshEnabled;
    const toggleBtn = document.getElementById('toggleAutoRefresh');
    if (toggleBtn) {
        toggleBtn.innerHTML = autoRefreshEnabled ? '<i class="fas fa-pause"></i> Pausar auto-refresh' : '<i class="fas fa-play"></i> Reanudar auto-refresh';
        toggleBtn.classList.remove('btn-info', 'btn-secondary');
        toggleBtn.classList.add(autoRefreshEnabled ? 'btn-info' : 'btn-secondary');
    }
    if (autoRefreshEnabled) startAutoRefresh();
    else if (refreshInterval) clearInterval(refreshInterval);
}

function startAutoRefresh() {
    if (refreshInterval) clearInterval(refreshInterval);
    if (autoRefreshEnabled) refreshInterval = setInterval(loadData, 30000);
}

// ========== INICIALIZACIÓN ==========
document.addEventListener('DOMContentLoaded', () => {
    // Botón toggle auto-refresh
    if (!document.getElementById('toggleAutoRefresh')) {
        const refreshContainer = document.querySelector('#refreshBtn')?.parentElement;
        if (refreshContainer) {
            const toggleBtn = document.createElement('button');
            toggleBtn.id = 'toggleAutoRefresh';
            toggleBtn.className = 'btn btn-info ms-2';
            toggleBtn.innerHTML = '<i class="fas fa-pause"></i> Pausar auto-refresh';
            toggleBtn.onclick = toggleAutoRefresh;
            refreshContainer.appendChild(toggleBtn);
        }
    }

    // Botón exportar Excel
    const exportExcelBtn = document.getElementById('exportExcelBtn');
    if (exportExcelBtn) exportExcelBtn.addEventListener('click', exportToExcel);

    // Botón análisis IA
    const aiBtn = document.getElementById('aiAnalysisBtn');
    if (aiBtn) aiBtn.addEventListener('click', showAIAnalysis);

    // Botón reintento
    const retryBtn = document.getElementById('retryBtn');
    if (retryBtn) retryBtn.addEventListener('click', () => loadData());

    // Selectores
    const eqSelect = document.getElementById('equipmentSelect');
    if (eqSelect) {
        eqSelect.addEventListener('change', (e) => {
            selectedEquipment = e.target.value;
            loadData();
            // Sincronizar corazón flotante
            setTimeout(syncFloatingHeart, 200);
        });
    }

    const periodSelect = document.getElementById('periodSelect');
    if (periodSelect) {
        periodSelect.addEventListener('change', () => {
            selectedPeriod = periodSelect.value;
            loadData();
            // Sincronizar corazón flotante
            setTimeout(syncFloatingHeart, 200);
        });
    }

    const refreshBtn = document.getElementById('refreshBtn');
    if (refreshBtn) refreshBtn.addEventListener('click', () => loadData());

    setTimeout(() => {
        initCharts();
        initTheme();

        // IMPORTANTE: Inicializar el corazón flotante arrastrable
        if (typeof DraggableFloatingHeart !== 'undefined' && document.getElementById('floatingHeartIcon')) {
            window.draggableHeart = new DraggableFloatingHeart();
            console.log('Corazón flotante arrastrable inicializado');
        } else {
            console.warn('DraggableFloatingHeart no está definido o no se encontró floatingHeartIcon');
        }

        loadData();
        startAutoRefresh();

        // Sincronizar corazón flotante después de cargar datos
        setTimeout(syncFloatingHeart, 500);
    }, 100);
});