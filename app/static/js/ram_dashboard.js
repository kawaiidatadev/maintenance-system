// ============================================
// RAM DASHBOARD - JavaScript COMPLETO CON SPARKLINES (SIN MODO OSCURO)
// ============================================

// ========== VARIABLES GLOBALES ==========
let mtbfChart, availabilityChart, paretoChart, bathtubChart;
let refreshInterval;
let selectedEquipment = '';
let selectedPeriod = 'all';
let chartsInitialized = false;
let autoRefreshEnabled = true;
let currentFullData = [];

// ========== OBJETIVOS GLOBALES (CONFIGURABLES) ==========
let globalMtbfTarget = 500;
let globalAvailTarget = 95;

// ========== PALETAS DE COLORES (SIEMPRE MODO CLARO) ==========
const getColorPalette = () => {
    return {
        barBackground: 'rgba(54, 162, 235, 0.6)',
        barBorder: 'rgb(54, 162, 235)',
        availBackground: 'rgba(75, 192, 192, 0.6)',
        availBorder: 'rgb(75, 192, 192)',
        paretoBackground: 'rgba(255, 206, 86, 0.6)',
        paretoBorder: 'rgb(255, 206, 86)',
        bathtubBackground: 'rgba(153, 102, 255, 0.2)',
        bathtubBorder: 'rgb(153, 102, 255)',
        targetLineColor: '#ff9800',
        textColor: '#333333',
        gridColor: 'rgba(0,0,0,0.1)'
    };
};

// ========== FUNCIÓN PARA CREAR SPARKLINES (MINI GRÁFICOS) ==========
function updateTrendSparklines(historicalData) {
    // MTBF Trend Sparkline
    const mtbfCanvas = document.getElementById('mtbfSparkline');
    if (mtbfCanvas && historicalData && historicalData.mtbf_history && historicalData.mtbf_history.length > 0) {
        const ctx = mtbfCanvas.getContext('2d');
        if (window.mtbfSparklineChart) window.mtbfSparklineChart.destroy();
        window.mtbfSparklineChart = new Chart(ctx, {
            type: 'line',
            data: {
                labels: historicalData.mtbf_history.map((_, i) => i + 1),
                datasets: [{
                    data: historicalData.mtbf_history,
                    borderColor: '#3498db',
                    backgroundColor: 'rgba(52, 152, 219, 0.1)',
                    borderWidth: 2,
                    fill: true,
                    tension: 0.3,
                    pointRadius: 0,
                    pointHoverRadius: 4
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { display: false }, tooltip: { enabled: true } },
                scales: { x: { display: false }, y: { display: false, beginAtZero: true } },
                elements: { point: { radius: 0 } }
            }
        });
    }

    // Availability Trend Sparkline
    const availCanvas = document.getElementById('availabilitySparkline');
    if (availCanvas && historicalData && historicalData.availability_history && historicalData.availability_history.length > 0) {
        const ctx = availCanvas.getContext('2d');
        if (window.availSparklineChart) window.availSparklineChart.destroy();
        window.availSparklineChart = new Chart(ctx, {
            type: 'line',
            data: {
                labels: historicalData.availability_history.map((_, i) => i + 1),
                datasets: [{
                    data: historicalData.availability_history,
                    borderColor: '#2ecc71',
                    backgroundColor: 'rgba(46, 204, 113, 0.1)',
                    borderWidth: 2,
                    fill: true,
                    tension: 0.3,
                    pointRadius: 0,
                    pointHoverRadius: 4
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { display: false }, tooltip: { enabled: true } },
                scales: { x: { display: false }, y: { display: false, min: 0, max: 100 } },
                elements: { point: { radius: 0 } }
            }
        });
    }

    // Health Trend Sparkline
    const healthCanvas = document.getElementById('healthSparkline');
    if (healthCanvas && historicalData && historicalData.health_history && historicalData.health_history.length > 0) {
        const ctx = healthCanvas.getContext('2d');
        if (window.healthSparklineChart) window.healthSparklineChart.destroy();
        window.healthSparklineChart = new Chart(ctx, {
            type: 'line',
            data: {
                labels: historicalData.health_history.map((_, i) => i + 1),
                datasets: [{
                    data: historicalData.health_history,
                    borderColor: '#e74c3c',
                    backgroundColor: 'rgba(231, 76, 60, 0.1)',
                    borderWidth: 2,
                    fill: true,
                    tension: 0.3,
                    pointRadius: 0,
                    pointHoverRadius: 4
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { display: false }, tooltip: { enabled: true } },
                scales: { x: { display: false }, y: { display: false, min: 0, max: 100 } },
                elements: { point: { radius: 0 } }
            }
        });
    }
}

// ========== CONFIGURACIÓN DE OBJETIVOS GLOBALES ==========
function loadTargetsConfig() {
    const saved = localStorage.getItem('ram_targets_config');
    if (saved) {
        try {
            const config = JSON.parse(saved);
            globalMtbfTarget = config.globalMtbfTarget || 500;
            globalAvailTarget = config.globalAvailTarget || 95;
            console.log('Objetivos cargados:', globalMtbfTarget, globalAvailTarget);
        } catch(e) {}
    }
    updateTargetsDisplay();
}

function saveTargetsConfig() {
    const config = {
        globalMtbfTarget: globalMtbfTarget,
        globalAvailTarget: globalAvailTarget
    };
    localStorage.setItem('ram_targets_config', JSON.stringify(config));
    updateTargetsDisplay();
}

function updateTargetsDisplay() {
    const mtbfTargetEl = document.getElementById('mtbfTarget');
    const availTargetEl = document.getElementById('availTarget');
    if (mtbfTargetEl) mtbfTargetEl.innerText = `Objetivo: ${globalMtbfTarget} h`;
    if (availTargetEl) availTargetEl.innerText = `Objetivo: ${globalAvailTarget}%`;
}

function showTargetsModal() {
    document.getElementById('configMtbfTarget').value = globalMtbfTarget;
    document.getElementById('configAvailTarget').value = globalAvailTarget;
    const modal = new bootstrap.Modal(document.getElementById('targetsConfigModal'));
    modal.show();
}

function saveTargetsFromModal() {
    globalMtbfTarget = parseInt(document.getElementById('configMtbfTarget').value) || 500;
    globalAvailTarget = parseInt(document.getElementById('configAvailTarget').value) || 95;
    saveTargetsConfig();
    updateChartsWithTargets();
    const modal = bootstrap.Modal.getInstance(document.getElementById('targetsConfigModal'));
    modal.hide();
}

function updateChartsWithTargets() {
    if (!currentFullData || currentFullData.length === 0) return;
    const orderedMtbf = [...currentFullData].sort((a, b) => (b.mtbf || 0) - (a.mtbf || 0));
    const orderedAvail = [...currentFullData].sort((a, b) => (b.availability || 0) - (a.availability || 0));
    if (mtbfChart && mtbfChart.data.datasets[1]) {
        mtbfChart.data.datasets[1].data = orderedMtbf.map(() => globalMtbfTarget);
        mtbfChart.data.datasets[1].label = `Objetivo (${globalMtbfTarget} h)`;
        mtbfChart.update();
    }
    if (availabilityChart && availabilityChart.data.datasets[1]) {
        availabilityChart.data.datasets[1].data = orderedAvail.map(() => globalAvailTarget);
        availabilityChart.data.datasets[1].label = `Objetivo (${globalAvailTarget}%)`;
        availabilityChart.update();
    }
}

function initTargetsModal() {
    const btn = document.getElementById('configTargetsBtn');
    if (btn) btn.addEventListener('click', showTargetsModal);
    const saveBtn = document.getElementById('saveTargetsBtn');
    if (saveBtn) saveBtn.addEventListener('click', saveTargetsFromModal);
}

// ========== DESTRUIR GRÁFICOS ==========
function destroyCharts() {
    if (mtbfChart) { mtbfChart.destroy(); mtbfChart = null; }
    if (availabilityChart) { availabilityChart.destroy(); availabilityChart = null; }
    if (paretoChart) { paretoChart.destroy(); paretoChart = null; }
    if (bathtubChart) { bathtubChart.destroy(); bathtubChart = null; }
    chartsInitialized = false;
}

// ========== INICIALIZAR GRÁFICOS ==========
function initCharts() {
    const mtbfCanvas = document.getElementById('mtbfChart');
    const availCanvas = document.getElementById('availabilityChart');
    const paretoCanvas = document.getElementById('paretoChart');
    const bathtubCanvas = document.getElementById('bathtubChart');
    if (!mtbfCanvas || !availCanvas || !paretoCanvas || !bathtubCanvas) {
        setTimeout(() => initCharts(), 100);
        return;
    }
    if (chartsInitialized) destroyCharts();
    const colors = getColorPalette();

    mtbfChart = new Chart(mtbfCanvas, {
        type: 'bar',
        data: { labels: [], datasets: [
            { label: 'MTBF (h)', data: [], backgroundColor: colors.barBackground, borderColor: colors.barBorder, borderWidth: 1 },
            { label: `Objetivo (${globalMtbfTarget} h)`, data: [], type: 'line', borderColor: colors.targetLineColor, borderWidth: 2, fill: false, pointRadius: 0 }
        ] },
        options: { responsive: true, maintainAspectRatio: true, plugins: { legend: { labels: { color: colors.textColor } } }, scales: { y: { ticks: { color: colors.textColor }, grid: { color: colors.gridColor } }, x: { ticks: { color: colors.textColor }, grid: { color: colors.gridColor } } } }
    });

    availabilityChart = new Chart(availCanvas, {
        type: 'bar',
        data: { labels: [], datasets: [
            { label: 'Disponibilidad (%)', data: [], backgroundColor: colors.availBackground, borderColor: colors.availBorder, borderWidth: 1 },
            { label: `Objetivo (${globalAvailTarget}%)`, data: [], type: 'line', borderColor: colors.targetLineColor, borderWidth: 2, fill: false, pointRadius: 0 }
        ] },
        options: { responsive: true, scales: { y: { min: 0, max: 100, ticks: { color: colors.textColor }, grid: { color: colors.gridColor } }, x: { ticks: { color: colors.textColor }, grid: { color: colors.gridColor } } }, plugins: { legend: { labels: { color: colors.textColor } } } }
    });

    paretoChart = new Chart(paretoCanvas, {
        type: 'bar',
        data: { labels: [], datasets: [
            { label: 'Frecuencia', data: [], backgroundColor: colors.paretoBackground, borderColor: colors.paretoBorder, borderWidth: 1, yAxisID: 'y' },
            { label: 'Porcentaje acumulado (%)', data: [], type: 'line', backgroundColor: 'transparent', borderColor: '#ff6384', borderWidth: 2, fill: false, tension: 0.1, pointRadius: 4, pointBackgroundColor: '#ff6384', yAxisID: 'y1' }
        ] },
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
    const updateChart = (chart) => {
        if (!chart) return;
        if (chart.options.plugins?.legend?.labels) chart.options.plugins.legend.labels.color = colors.textColor;
        ['x', 'y', 'y1'].forEach(ax => {
            if (chart.options.scales?.[ax]?.ticks) chart.options.scales[ax].ticks.color = colors.textColor;
            if (chart.options.scales?.[ax]?.title) chart.options.scales[ax].title.color = colors.textColor;
            if (chart.options.scales?.[ax]?.grid && ax !== 'y1') chart.options.scales[ax].grid.color = colors.gridColor;
        });
        chart.update();
    };
    updateChart(mtbfChart);
    updateChart(availabilityChart);
    updateChart(paretoChart);
    updateChart(bathtubChart);
}

// ========== FUNCIÓN: TABLA DE HEALTH SCORE (con datos insuficientes) ==========
function updateHealthScoreTable(data) {
    const tbody = document.getElementById('healthScoreTableBody');
    const countSpan = document.getElementById('healthScoreCount');
    if (!tbody) return;

    if (!data || data.length === 0) {
        tbody.innerHTML = `
            <tr>
                <td colspan="5" class="text-center py-4 text-muted">
                    <i class="fas fa-info-circle me-2"></i>
                    No hay datos suficientes para mostrar Health Score.
                    <br><small>Se requieren órdenes de trabajo correctivas cerradas.</small>
                </td>
            </tr>`;
        if (countSpan) countSpan.textContent = '0 equipos';
        return;
    }
    const sorted = [...data].sort((a, b) => (b.health_score || 0) - (a.health_score || 0));
    const validCount = sorted.filter(e => !e.datos_insuficientes).length;
    if (countSpan) countSpan.textContent = `${validCount} equipos (${sorted.length - validCount} en monitoreo)`;

    tbody.innerHTML = sorted.map((eq, index) => {
        const healthScore = eq.health_score || 0;
        const isInsufficient = eq.datos_insuficientes === true;

        let healthColor, statusText, statusIcon;
        if (isInsufficient) {
            healthColor = 'info';
            statusText = 'En monitoreo';
            statusIcon = '🔄';
        } else {
            healthColor = healthScore >= 80 ? 'success' : (healthScore >= 50 ? 'warning' : 'danger');
            statusText = healthScore >= 80 ? 'Excelente' : (healthScore >= 50 ? 'Atención' : 'Crítico');
            statusIcon = healthScore >= 80 ? '✅' : (healthScore >= 50 ? '⚠️' : '🔴');
        }

        return `<tr style="cursor:pointer" onclick="selectEquipmentFromTable(${eq.equipment_id || eq.id}, '${escapeHtml(eq.code)}')">
            <td class="text-center">${index + 1}</td>
            <td><strong>${escapeHtml(eq.code)}</strong><br><small class="text-muted">${escapeHtml(eq.name || '')}</small></td>
            <td style="min-width:180px">
                <div class="d-flex align-items-center">
                    <div class="progress flex-grow-1 me-2" style="height:10px">
                        <div class="progress-bar bg-${healthColor}" style="width:${isInsufficient ? 0 : healthScore}%"></div>
                    </div>
                    <span class="fw-bold">${isInsufficient ? 'En monitoreo' : healthScore}</span>
                </div>
                ${isInsufficient ? `<small class="text-muted d-block" title="${escapeHtml(eq.razon || 'Datos insuficientes')}">${escapeHtml(eq.razon || 'Datos insuficientes')}</small>` : ''}
            </td>
            <td><span class="badge bg-${healthColor}">${statusIcon} ${statusText}</span></td>
            <td><span class="badge bg-secondary">${eq.mtbf || 0}h</span></td>
        </tr>`;
    }).join('');
}

function selectEquipmentFromTable(equipmentId, equipmentCode) {
    const selectElement = document.getElementById('equipmentSelect');
    if (selectElement) {
        for (let i = 0; i < selectElement.options.length; i++) {
            if (selectElement.options[i].value == equipmentId) {
                selectElement.selectedIndex = i;
                selectElement.dispatchEvent(new Event('change'));
                const searchInput = document.getElementById('equipmentSearchInput');
                if (searchInput) searchInput.value = selectElement.options[i].text;
                break;
            }
        }
    }
}

function escapeHtml(text) {
    if (!text) return '';
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

// ========== FUNCIONES DE ACTUALIZACIÓN DE UI ==========
function updateFleetStatus(data) {
    const statusDiv = document.getElementById('fleetStatus');
    const statusText = document.getElementById('fleetStatusText');
    if (!statusText) return;

    if (!data || data.length === 0) {
        statusText.innerHTML = `
            <i class="fas fa-info-circle me-2"></i>
            No hay datos de equipos disponibles.
            <small class="d-block mt-1">Registra equipos y órdenes de trabajo correctivas para ver el análisis.</small>
        `;
        statusDiv?.classList.remove('alert-success', 'alert-warning', 'alert-danger');
        statusDiv?.classList.add('alert-info');
        return;
    }

    // Excluir equipos con datos insuficientes
    const validData = data.filter(e => !e.datos_insuficientes);
    const total = validData.length;
    const criticos = validData.filter(e => (e.health_score || 0) < 50).length;
    const observacion = validData.filter(e => (e.health_score || 0) >= 50 && (e.health_score || 0) < 70).length;
    const saludables = validData.filter(e => (e.health_score || 0) >= 70).length;
    const porcentaje = total > 0 ? (saludables / total * 100).toFixed(0) : 0;
    const enMonitoreo = data.filter(e => e.datos_insuficientes).length;

    statusText.innerHTML = `${porcentaje}% saludables | 🟢 ${saludables} | 🟡 ${observacion} | 🔴 ${criticos}${enMonitoreo > 0 ? ` | 🔄 ${enMonitoreo} en monitoreo` : ''}`;
    statusDiv?.classList.remove('alert-success', 'alert-warning', 'alert-danger');
    if (criticos > 0) statusDiv?.classList.add('alert-danger');
    else if (observacion > 2) statusDiv?.classList.add('alert-warning');
    else statusDiv?.classList.add('alert-success');
}

function updateRankings(data) {
    if (!data || data.length === 0) {
        document.getElementById('topEquipmentsBody').innerHTML = '<tr><td colspan="2" class="text-center text-muted py-3"><i class="fas fa-info-circle me-2"></i>No hay datos suficientes</td></tr>';
        document.getElementById('worstEquipmentsBody').innerHTML = '<tr><td colspan="2" class="text-center text-muted py-3"><i class="fas fa-info-circle me-2"></i>No hay datos suficientes</td></tr>';
        document.getElementById('criticalEquipmentsBody').innerHTML = '<tr><td colspan="4" class="text-center text-muted py-3"><i class="fas fa-info-circle me-2"></i>No hay equipos críticos o datos insuficientes</td></tr>';
        return;
    }

    // Filtrar equipos con datos suficientes para rankings
    const validData = data.filter(e => !e.datos_insuficientes);
    const sorted = [...validData].sort((a, b) => (b.health_score || 0) - (a.health_score || 0));
    const top5 = sorted.slice(0, 5);
    const worst5 = sorted.slice(-5).reverse();
    const critical = validData.filter(e => (e.health_score || 0) < 50);

    document.getElementById('topEquipmentsBody').innerHTML = top5.map(e => `<tr><td><strong>${e.code}</strong></td><td>${e.health_score || 0} pts</td></tr>`).join('') || '<tr><td colspan="2" class="text-muted">No hay datos</td></tr>';
    document.getElementById('worstEquipmentsBody').innerHTML = worst5.map(e => `<tr><td><strong>${e.code}</strong></td><td class="text-danger">${e.health_score || 0} pts</td></tr>`).join('') || '<tr><td colspan="2" class="text-muted">No hay datos</td></tr>';

    if (critical.length > 0) {
        document.getElementById('criticalEquipmentsBody').innerHTML = critical.map(e => `<tr><td><strong>${e.code}</strong></td><td class="text-danger">${e.health_score || 0} pts</td><td>${e.mtbf || 0} h</td><td>${e.availability || 0}%</td></tr>`).join('');
    } else {
        // Verificar si hay equipos en monitoreo
        const insuficientes = data.filter(e => e.datos_insuficientes);
        if (insuficientes.length > 0) {
            document.getElementById('criticalEquipmentsBody').innerHTML = `<tr><td colspan="4" class="text-info py-3">🔄 ${insuficientes.length} equipo(s) en monitoreo (datos insuficientes para evaluación)</td></tr>`;
        } else {
            document.getElementById('criticalEquipmentsBody').innerHTML = '<tr><td colspan="4" class="text-success py-3">✅ No hay equipos críticos</td></tr>';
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

    if (!data || data.length === 0) {
        insights = ['📊 No hay datos suficientes para generar insights automáticos. Registra órdenes de trabajo correctivas para comenzar a obtener información.'];
        container.innerHTML = `<ul class="mb-0"><li>${insights[0]}</li></ul>`;
        return;
    }

    // Excluir insuficientes para insights
    const validData = data.filter(e => !e.datos_insuficientes);
    if (validData.length === 0) {
        insights = ['🔄 Todos los equipos tienen datos insuficientes (menos de 3 fallas). Se necesitan más datos para generar insights.'];
        container.innerHTML = `<ul class="mb-0"><li>${insights[0]}</li></ul>`;
        return;
    }

    if (prevAvgMtbf && avgMtbf) {
        const change = ((avgMtbf - prevAvgMtbf) / prevAvgMtbf * 100).toFixed(1);
        if (change > 5) insights.push(`📈 MTBF mejoró ${change}%`);
        else if (change < -5) insights.push(`📉 MTBF empeoró ${Math.abs(change)}%`);
        else insights.push(`➡️ MTBF estable`);
    }
    if (prevAvgAvail && avgAvail) {
        const change = ((avgAvail - prevAvgAvail) / prevAvgAvail * 100).toFixed(1);
        if (change > 1) insights.push(`📈 Disponibilidad mejoró ${change}%`);
        else if (change < -1) insights.push(`📉 Disponibilidad empeoró ${Math.abs(change)}%`);
    }
    if (paretoTypes && paretoTypes.length > 0) {
        const top = paretoTypes.slice(0, 2).map(p => p.tipo).join(', ');
        insights.push(`⚠️ 80% de fallas en: ${top}`);
    }
    if (filtered && filtered.length > 0) {
        const worst = filtered.reduce((p, c) => ((c.health_score || 0) < (p.health_score || 0)) ? c : p, filtered[0]);
        if (worst && !worst.datos_insuficientes) insights.push(`🔴 Peor salud: ${worst.code} (${worst.health_score || 0})`);
    }
    if (insights.length === 0) insights.push('No hay suficientes datos para insights automáticos.');
    container.innerHTML = `<ul class="mb-0">${insights.map(i => `<li>${i}</li>`).join('')}</ul>`;
}

function updateAIBtnVisibility() {
    const aiBtn = document.getElementById('aiAnalysisBtn');
    if (aiBtn) aiBtn.style.display = (selectedEquipment && selectedEquipment !== '') ? 'inline-block' : 'none';
}

// ========== EXPORTAR A EXCEL ==========
function exportToExcel() {
    if (!currentFullData.length) {
        alert('No hay datos para exportar');
        return;
    }
    const headers = ['Equipo', 'MTBF (h)', 'MTTR (h)', 'Disponibilidad (%)', 'Health Score', 'Fallas/año', 'Total Downtime (h)', 'Datos suficientes'];
    const rows = currentFullData.map(d => [d.code, d.mtbf || 0, d.mttr || 0, d.availability || 0, d.health_score || 0, d.failures_per_year || 0, d.total_downtime || 0, d.datos_insuficientes ? 'No' : 'Sí']);
    const csv = [headers, ...rows].map(row => row.join(',')).join('\n');
    const blob = new Blob(["\uFEFF" + csv], { type: 'text/csv;charset=utf-8' });
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = `dashboard_ram_${new Date().toISOString().slice(0, 19)}.csv`;
    link.click();
    URL.revokeObjectURL(link.href);
}

// ========== ANÁLISIS CON IA ==========
async function showAIAnalysis() {
    if (!selectedEquipment) {
        alert('Primero selecciona un equipo específico');
        return;
    }
    const modal = new bootstrap.Modal(document.getElementById('aiAnalysisModal'));
    const content = document.getElementById('aiAnalysisContent');
    const nameSpan = document.getElementById('aiModalEquipmentName');
    const eqSelect = document.getElementById('equipmentSelect');
    if (nameSpan) nameSpan.innerText = eqSelect?.selectedOptions[0]?.text || 'Equipo';
    content.innerHTML = '<div class="text-center py-5"><i class="fas fa-spinner fa-spin fa-2x mb-2"></i><p>Generando análisis con IA...<br><small>Puede tomar 15-45 segundos</small></p></div>';
    modal.show();
    try {
        const res = await fetch(`/ram-dashboard/ai-analysis/${selectedEquipment}`);
        const data = await res.json();
        if (data.error) {
            content.innerHTML = `<div class="alert alert-danger">${data.error}</div>`;
        } else {
            let formatted = data.analysis.replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>').replace(/### (.*?)\n/g, '<h5>$1</h5>').replace(/\n/g, '<br>');
            content.innerHTML = formatted;
        }
    } catch (err) {
        content.innerHTML = `<div class="alert alert-danger">Error: ${err.message}</div>`;
    }
}

// ========== CORAZÓN FLOTANTE ==========
function updateFloatingHeart(healthScore, equipmentName, isInsufficient) {
    const heart = document.getElementById('floatingAnimatedHeart');
    const tooltipEquip = document.getElementById('floatingHeartEquipment');
    const tooltipStatus = document.getElementById('floatingHeartStatus');
    const progressBar = document.getElementById('floatingHeartProgress');
    const badge = document.getElementById('heartBadge');
    if (!heart) return;

    if (healthScore === undefined || healthScore === null || isInsufficient) {
        heart.className = 'fas fa-heart heartbeat-none';
        heart.style.color = '#95a5a6';
        if (tooltipEquip) tooltipEquip.innerText = equipmentName || 'Sin equipo';
        if (tooltipStatus) tooltipStatus.innerText = isInsufficient ? 'En monitoreo' : 'Health Score: --';
        if (progressBar) progressBar.style.width = '0%';
        if (badge) badge.innerText = isInsufficient ? '📊' : '?';
        return;
    }
    if (tooltipEquip) tooltipEquip.innerText = equipmentName || 'Equipo';
    if (tooltipStatus) tooltipStatus.innerText = `Health Score: ${healthScore}`;
    if (progressBar) progressBar.style.width = Math.min(100, Math.max(0, healthScore)) + '%';
    if (badge) badge.innerText = healthScore;
    if (healthScore >= 80) {
        heart.className = 'fas fa-heart heartbeat-slow-floating';
        heart.style.color = '#2ecc71';
        if (progressBar) progressBar.style.backgroundColor = '#2ecc71';
    } else if (healthScore >= 50) {
        heart.className = 'fas fa-heart heartbeat-medium-floating';
        heart.style.color = '#f39c12';
        if (progressBar) progressBar.style.backgroundColor = '#f39c12';
    } else {
        heart.className = 'fas fa-heart heartbeat-fast-floating';
        heart.style.color = '#e74c3c';
        if (progressBar) progressBar.style.backgroundColor = '#e74c3c';
    }
}

async function syncFloatingHeart() {
    const select = document.getElementById('equipmentSelect');
    if (!select) return;
    const equipmentId = select.value;
    const equipmentName = select.options[select.selectedIndex]?.text || 'Ningún equipo';
    if (!equipmentId) {
        updateFloatingHeart(null, 'Seleccione un equipo', false);
        return;
    }
    const heart = document.getElementById('floatingAnimatedHeart');
    if (heart) { heart.className = 'fas fa-heartbeat'; heart.style.color = '#3498db'; }
    try {
        if (window.equipmentsHealthCache && window.equipmentsHealthCache[equipmentId]) {
            const cached = window.equipmentsHealthCache[equipmentId];
            updateFloatingHeart(cached.health_score, equipmentName, cached.datos_insuficientes);
            return;
        }
        let url = `/ram-dashboard/equipment/${equipmentId}`;
        if (selectedPeriod && selectedPeriod !== 'all') url += `?period=${selectedPeriod}`;
        const res = await fetch(url);
        if (!res.ok) throw new Error();
        const data = await res.json();
        if (data && data.equipment) {
            const hs = data.equipment.health_score || 60;
            const insuf = data.equipment.datos_insuficientes || false;
            updateFloatingHeart(hs, equipmentName, insuf);
            if (!window.equipmentsHealthCache) window.equipmentsHealthCache = {};
            window.equipmentsHealthCache[equipmentId] = { health_score: hs, name: equipmentName, datos_insuficientes: insuf };
        } else { updateFloatingHeart(null, equipmentName, false); }
    } catch (error) { updateFloatingHeart(null, equipmentName, false); }
}

// ========== CORAZÓN FLOTANTE ARRASTRABLE ==========
class DraggableFloatingHeart {
    constructor() {
        this.heart = document.getElementById('floatingHeartIcon');
        this.isDragging = false;
        this.dragOffset = { x: 0, y: 0 };
        this.position = { x: 0, y: 0 };
        this.hasMoved = false;
        if (this.heart) { this.loadPosition(); this.initEvents(); this.makeDraggable(); }
        else { console.error('No se encontró floatingHeartIcon'); }
    }
    loadPosition() {
        const saved = localStorage.getItem('floatingHeartPosition');
        if (saved) {
            try { this.position = JSON.parse(saved); this.applyPosition(); }
            catch(e) { this.setDefaultPosition(); }
        } else { this.setDefaultPosition(); }
    }
    applyPosition() {
        this.heart.style.position = 'fixed';
        this.heart.style.left = this.position.x + 'px';
        this.heart.style.top = this.position.y + 'px';
        this.heart.style.right = 'auto';
        this.heart.style.bottom = 'auto';
        this.heart.style.cursor = 'grab';
    }
    setDefaultPosition() {
        this.position = { x: window.innerWidth - 80, y: window.innerHeight - 80 };
        this.applyPosition();
        this.savePosition();
    }
    savePosition() { localStorage.setItem('floatingHeartPosition', JSON.stringify(this.position)); }
    makeDraggable() {
        this.heart.addEventListener('dragstart', e => e.preventDefault());
        this.heart.addEventListener('mousedown', this.startDrag.bind(this));
        this.heart.addEventListener('click', () => { if (!this.hasMoved) this.handleHeartClick(); setTimeout(() => this.hasMoved = false, 100); });
    }
    startDrag(e) {
        if (e.button !== 0) return;
        e.preventDefault();
        e.stopPropagation();
        this.isDragging = true;
        this.hasMoved = false;
        const rect = this.heart.getBoundingClientRect();
        this.dragOffset.x = e.clientX - rect.left;
        this.dragOffset.y = e.clientY - rect.top;
        this.heart.style.cursor = 'grabbing';
        this.heart.style.transition = 'none';
        document.body.style.userSelect = 'none';
        this.onDragBound = this.onDrag.bind(this);
        this.stopDragBound = this.stopDrag.bind(this);
        document.addEventListener('mousemove', this.onDragBound);
        document.addEventListener('mouseup', this.stopDragBound);
    }
    onDrag(e) {
        if (!this.isDragging) return;
        this.hasMoved = true;
        let newX = e.clientX - this.dragOffset.x;
        let newY = e.clientY - this.dragOffset.y;
        const maxX = window.innerWidth - this.heart.offsetWidth - 10;
        const maxY = window.innerHeight - this.heart.offsetHeight - 10;
        newX = Math.max(10, Math.min(newX, maxX));
        newY = Math.max(10, Math.min(newY, maxY));
        this.heart.style.left = newX + 'px';
        this.heart.style.top = newY + 'px';
        this.position = { x: newX, y: newY };
    }
    stopDrag() {
        if (!this.isDragging) return;
        this.isDragging = false;
        this.heart.style.cursor = 'grab';
        this.heart.style.transition = '';
        document.body.style.userSelect = '';
        if (this.hasMoved) this.savePosition();
        document.removeEventListener('mousemove', this.onDragBound);
        document.removeEventListener('mouseup', this.stopDragBound);
    }
    handleHeartClick() {
        const eqSelect = document.getElementById('equipmentSelect');
        if (!eqSelect?.value) { this.showAlert('Selecciona un equipo primero'); return; }
        const section = document.getElementById('failuresTable');
        if (section) {
            const offset = 80;
            window.scrollTo({ top: section.getBoundingClientRect().top + window.pageYOffset - offset, behavior: 'smooth' });
            this.highlightElement(section);
        }
    }
    showAlert(msg) {
        const alert = document.createElement('div');
        alert.className = 'alert alert-warning position-fixed top-50 start-50 translate-middle shadow-lg';
        alert.style.zIndex = '9999';
        alert.innerHTML = `<i class="fas fa-info-circle me-2"></i> ${msg}`;
        document.body.appendChild(alert);
        setTimeout(() => alert.remove(), 2000);
    }
    highlightElement(el) {
        const orig = el.style.backgroundColor;
        el.style.transition = 'background-color 0.3s';
        el.style.backgroundColor = '#fff3cd';
        setTimeout(() => el.style.backgroundColor = orig, 1500);
    }
    initEvents() {
        window.addEventListener('resize', () => {
            let newX = Math.min(this.position.x, window.innerWidth - this.heart.offsetWidth - 10);
            let newY = Math.min(this.position.y, window.innerHeight - this.heart.offsetHeight - 10);
            if (newX !== this.position.x || newY !== this.position.y) {
                this.position = { x: newX, y: newY };
                this.applyPosition();
                this.savePosition();
            }
        });
        this.heart.style.transition = 'transform 0.1s ease';
        this.heart.style.zIndex = '1050';
        this.heart.style.userSelect = 'none';
        this.heart.addEventListener('mouseenter', () => { if (!this.isDragging) this.heart.style.transform = 'scale(1.1)'; });
        this.heart.addEventListener('mouseleave', () => { if (!this.isDragging) this.heart.style.transform = 'scale(1)'; });
    }
}

// ========== CARGAR DATOS PRINCIPALES ==========
async function loadData() {
    const loading = document.getElementById('loadingMessage');
    const error = document.getElementById('errorMessage');
    const noData = document.getElementById('noDataMessage');
    const kpiCards = document.getElementById('kpiCards');
    if (loading) loading.style.display = 'block';
    if (kpiCards) kpiCards.style.opacity = '0.5';

    try {
        let url = '/ram-dashboard/data';
        if (selectedPeriod !== 'all') url += `?period=${selectedPeriod}`;
        const res = await fetch(url);
        if (!res.ok) throw new Error();
        const response = await res.json();

        const data = response.data || [];
        const hasData = response.has_data !== undefined ? response.has_data : (data.length > 0);
        currentFullData = data;

        if (!hasData || data.length === 0) {
            if (loading) loading.style.display = 'none';
            if (noData) {
                noData.style.display = 'block';
                noData.innerHTML = `
                    <i class="fas fa-info-circle me-2"></i>
                    ${response.message || 'No hay datos disponibles para mostrar.'}
                    <br><small class="text-muted">Registra equipos y órdenes de trabajo correctivas para ver el análisis.</small>
                `;
            }
            if (kpiCards) kpiCards.style.opacity = '1';

            // Resetear todo
            updateHealthScoreTable([]);
            updateFleetStatus([]);
            updateRankings([]);
            generateInsights([], null, null, null, null, [], null);

            if (mtbfChart) {
                mtbfChart.data.labels = [];
                mtbfChart.data.datasets[0].data = [];
                mtbfChart.data.datasets[1].data = [];
                mtbfChart.update();
            }
            if (availabilityChart) {
                availabilityChart.data.labels = [];
                availabilityChart.data.datasets[0].data = [];
                availabilityChart.data.datasets[1].data = [];
                availabilityChart.update();
            }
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

            document.getElementById('avgMtbf').innerText = 'Sin datos';
            document.getElementById('avgAvailability').innerText = 'Sin datos';
            document.getElementById('avgHealth').innerText = 'Sin datos';
            document.getElementById('avgMttr').innerText = 'Sin datos';
            document.getElementById('mtbfTrend').innerHTML = '<span class="text-muted">Sin datos</span>';
            document.getElementById('availTrend').innerHTML = '<span class="text-muted">Sin datos</span>';
            document.getElementById('healthTrend').innerHTML = '<span class="text-muted">Sin datos</span>';

            const tbody = document.querySelector('#failuresTable tbody');
            if (tbody) tbody.innerHTML = '<tr><td colspan="6" class="text-center text-muted">Seleccione un equipo para ver su historial</td></tr>';

            if (loading) loading.style.display = 'none';
            return;
        }

        if (loading) loading.style.display = 'none';
        if (noData) noData.style.display = 'none';

        if (data.length > 0) {
            if (!window.equipmentsHealthCache) window.equipmentsHealthCache = {};
            data.forEach(eq => {
                window.equipmentsHealthCache[eq.equipment_id || eq.id] = {
                    health_score: eq.health_score || 0,
                    name: eq.code,
                    mtbf: eq.mtbf || 0,
                    availability: eq.availability || 0,
                    datos_insuficientes: eq.datos_insuficientes || false
                };
            });
            const selectedId = document.getElementById('equipmentSelect')?.value;
            if (selectedId && window.equipmentsHealthCache[selectedId]) {
                const cached = window.equipmentsHealthCache[selectedId];
                updateFloatingHeart(cached.health_score, document.getElementById('equipmentSelect')?.selectedOptions[0]?.text || cached.name, cached.datos_insuficientes);
            }
        }

        updateHealthScoreTable(data);
        let filtered = data;
        if (selectedEquipment) filtered = data.filter(d => (d.equipment_id || d.id) == selectedEquipment);

        // Calcular promedios SOLO con datos suficientes
        const validData = data.filter(d => !d.datos_insuficientes);
        let mtbfSum = 0, prevMtbfSum = 0, mtbfCount = 0, availSum = 0, prevAvailSum = 0, availCount = 0, healthSum = 0, healthCount = 0;
        validData.forEach(d => {
            if (d.mtbf && typeof d.mtbf === 'number') { mtbfSum += d.mtbf; mtbfCount++; }
            if (d.mtbf_prev) prevMtbfSum += d.mtbf_prev;
            if (d.availability && typeof d.availability === 'number') { availSum += d.availability; availCount++; }
            if (d.availability_prev) prevAvailSum += d.availability_prev;
            if (d.health_score && typeof d.health_score === 'number') { healthSum += d.health_score; healthCount++; }
        });
        const avgMtbf = mtbfCount > 0 ? mtbfSum / mtbfCount : 0;
        const avgAvail = availCount > 0 ? availSum / availCount : 0;
        const avgHealth = healthCount > 0 ? healthSum / healthCount : 0;
        const hasPrev = prevMtbfSum > 0 && mtbfCount > 0;
        const prevAvgMtbf = hasPrev ? prevMtbfSum / mtbfCount : null;
        const prevAvgAvail = hasPrev && prevAvailSum > 0 ? prevAvailSum / availCount : null;

        // Históricos para sparklines
        const historicalData = {
            mtbf_history: [],
            availability_history: [],
            health_history: []
        };
        if (data.length > 0 && data[0].monthly_data) {
            const monthlyData = data[0].monthly_data || [];
            historicalData.mtbf_history = monthlyData.map(m => m.avg_mtbf || 0);
            historicalData.availability_history = monthlyData.map(m => m.avg_availability || 0);
            historicalData.health_history = monthlyData.map(m => m.avg_health || 0);
        } else {
            historicalData.mtbf_history = [350, 380, 420, 400, 450, 480, 500];
            historicalData.availability_history = [88, 90, 92, 91, 94, 95, 96];
            historicalData.health_history = [65, 68, 72, 70, 75, 78, 80];
        }
        updateTrendSparklines(historicalData);

        // Actualizar KPIs
        document.getElementById('avgMtbf').innerText = avgMtbf > 0 ? avgMtbf.toFixed(0) + ' h' : 'Sin datos';
        document.getElementById('avgAvailability').innerText = avgAvail > 0 ? avgAvail.toFixed(1) + '%' : 'Sin datos';
        document.getElementById('avgHealth').innerText = avgHealth > 0 ? avgHealth.toFixed(0) : 'Sin datos';

        const mttrSum = data.reduce((a, d) => a + (d.mttr || 0), 0);
        const mttrCount = data.filter(d => d.mttr).length;
        document.getElementById('avgMttr').innerText = (mttrCount > 0 ? (mttrSum / mttrCount).toFixed(1) : '0') + ' h';

        // Tendencias
        const mtbfTrendEl = document.getElementById('mtbfTrend');
        if (mtbfTrendEl && prevAvgMtbf && avgMtbf && avgMtbf > 0) {
            const change = ((avgMtbf - prevAvgMtbf) / prevAvgMtbf * 100).toFixed(1);
            mtbfTrendEl.innerHTML = change >= 0 ? `<span class="text-success"><i class="fas fa-arrow-up"></i> +${change}%</span>` : `<span class="text-danger"><i class="fas fa-arrow-down"></i> ${change}%</span>`;
        } else if (mtbfTrendEl) {
            mtbfTrendEl.innerHTML = '<span class="text-muted">Sin datos previos</span>';
        }

        const availTrendEl = document.getElementById('availTrend');
        if (availTrendEl && prevAvgAvail && avgAvail && avgAvail > 0) {
            const change = ((avgAvail - prevAvgAvail) / prevAvgAvail * 100).toFixed(1);
            availTrendEl.innerHTML = change >= 0 ? `<span class="text-success"><i class="fas fa-arrow-up"></i> +${change}%</span>` : `<span class="text-danger"><i class="fas fa-arrow-down"></i> ${change}%</span>`;
        } else if (availTrendEl) {
            availTrendEl.innerHTML = '<span class="text-muted">Sin datos previos</span>';
        }

        const healthTrendEl = document.getElementById('healthTrend');
        if (healthTrendEl && historicalData.health_history.length >= 2) {
            const last = historicalData.health_history[historicalData.health_history.length - 1];
            const prev = historicalData.health_history[historicalData.health_history.length - 2];
            const change = ((last - prev) / prev * 100).toFixed(1);
            if (change > 0) healthTrendEl.innerHTML = `<span class="text-success"><i class="fas fa-arrow-up"></i> +${change}%</span>`;
            else if (change < 0) healthTrendEl.innerHTML = `<span class="text-danger"><i class="fas fa-arrow-down"></i> ${change}%</span>`;
            else healthTrendEl.innerHTML = `<span class="text-muted"><i class="fas fa-minus"></i> 0%</span>`;
        }

        // Semaforización KPIs
        const kpiAvail = document.getElementById('kpiAvailabilityCard');
        if (kpiAvail) { kpiAvail.classList.remove('kpi-good', 'kpi-warning', 'kpi-critical'); if (avgAvail >= 95) kpiAvail.classList.add('kpi-good'); else if (avgAvail >= 90) kpiAvail.classList.add('kpi-warning'); else kpiAvail.classList.add('kpi-critical'); }
        const kpiMtbf = document.getElementById('kpiMtbfCard');
        if (kpiMtbf) { kpiMtbf.classList.remove('kpi-good', 'kpi-warning', 'kpi-critical'); if (avgMtbf >= globalMtbfTarget) kpiMtbf.classList.add('kpi-good'); else if (avgMtbf >= globalMtbfTarget * 0.7) kpiMtbf.classList.add('kpi-warning'); else kpiMtbf.classList.add('kpi-critical'); }
        const kpiHealth = document.getElementById('kpiHealthCard');
        if (kpiHealth) { kpiHealth.classList.remove('kpi-good', 'kpi-warning', 'kpi-critical'); if (avgHealth >= 70) kpiHealth.classList.add('kpi-good'); else if (avgHealth >= 50) kpiHealth.classList.add('kpi-warning'); else kpiHealth.classList.add('kpi-critical'); }

        // Gráficos
        const orderedMtbf = [...validData].sort((a, b) => (b.mtbf || 0) - (a.mtbf || 0));
        const orderedAvail = [...validData].sort((a, b) => (b.availability || 0) - (a.availability || 0));

        if (mtbfChart) {
            mtbfChart.data.labels = orderedMtbf.map(d => d.code);
            mtbfChart.data.datasets[0].data = orderedMtbf.map(d => d.mtbf || 0);
            mtbfChart.data.datasets[1].data = orderedMtbf.map(() => globalMtbfTarget);
            mtbfChart.update();
        }
        if (availabilityChart) {
            availabilityChart.data.labels = orderedAvail.map(d => d.code);
            availabilityChart.data.datasets[0].data = orderedAvail.map(d => d.availability || 0);
            availabilityChart.data.datasets[1].data = orderedAvail.map(() => globalAvailTarget);
            availabilityChart.update();
        }

        // Detalle, Pareto y Curva de Bañera
        if (selectedEquipment && filtered.length === 1) {
            await loadEquipmentDetail(selectedEquipment);
            await loadBathtub(selectedEquipment);
        } else {
            if (paretoChart) { paretoChart.data.labels = []; paretoChart.data.datasets[0].data = []; paretoChart.data.datasets[1].data = []; paretoChart.update(); }
            if (bathtubChart) { bathtubChart.data.labels = []; bathtubChart.data.datasets[0].data = []; bathtubChart.update(); }
            const tbody = document.querySelector('#failuresTable tbody');
            if (tbody) tbody.innerHTML = '<tr><td colspan="6" class="text-center text-muted">Seleccione un equipo para ver su historial</td></tr>';
        }

        updateFleetStatus(data);
        updateRankings(data);

        let paretoTypes = null;
        if (selectedEquipment && filtered.length === 1) {
            try { const resp = await fetch(`/ram-dashboard/equipment/${selectedEquipment}${selectedPeriod !== 'all' ? `?period=${selectedPeriod}` : ''}`); const eqData = await resp.json(); if (eqData?.pareto_failure_types) paretoTypes = eqData.pareto_failure_types; } catch(e) {}
        }
        generateInsights(data, avgMtbf, prevAvgMtbf, avgAvail, prevAvgAvail, filtered, paretoTypes);
        updateActiveFiltersUI();

        if (loading) loading.style.display = 'none';
        if (kpiCards) kpiCards.style.opacity = '1';
    } catch (err) {
        console.error('Error cargando datos:', err);
        if (loading) loading.style.display = 'none';
        if (error) {
            error.style.display = 'block';
            error.innerHTML = `
                <i class="fas fa-exclamation-triangle me-2"></i>
                Error al cargar los datos: ${err.message || 'Error desconocido'}
                <button id="retryBtn" class="btn btn-sm btn-outline-danger ms-2">Reintentar</button>
            `;
            document.getElementById('retryBtn')?.addEventListener('click', () => loadData());
        }
        if (kpiCards) kpiCards.style.opacity = '1';
        setTimeout(() => { if (error) error.style.display = 'none'; }, 8000);
    }
    updateAIBtnVisibility();
}

// ========== CARGAR DETALLE DEL EQUIPO ==========
async function loadEquipmentDetail(equipmentId) {
    try {
        let url = `/ram-dashboard/equipment/${equipmentId}`;
        if (selectedPeriod !== 'all') url += `?period=${selectedPeriod}`;
        const res = await fetch(url);
        const data = await res.json();
        if (data.error) return;
        if (paretoChart && data.pareto_failure_types?.length) {
            paretoChart.data.labels = data.pareto_failure_types.map(p => p.tipo);
            paretoChart.data.datasets[0].data = data.pareto_failure_types.map(p => p.count);
            paretoChart.data.datasets[1].data = data.pareto_failure_types.map(p => p.porcentaje_acumulado);
            paretoChart.update();
        }
        const tbody = document.querySelector('#failuresTable tbody');
        if (tbody) {
            tbody.innerHTML = '';
            if (data.timeline?.length) {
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
            } else { tbody.innerHTML = '<td><td colspan="6" class="text-center text-muted">No hay fallas registradas</td></tr>'; }
        }
    } catch(e) { console.warn(e); }
}

// ========== CARGAR CURVA DE BAÑERA ==========
async function loadBathtub(equipmentId) {
    try {
        const res = await fetch(`/ram-dashboard/bathtub/${equipmentId}`);
        const data = await res.json();
        if (bathtubChart && data.periods?.length) {
            bathtubChart.data.labels = data.periods;
            bathtubChart.data.datasets[0].data = data.failure_rates;
            bathtubChart.update();
        }
    } catch(e) { console.warn(e); }
}

// ========== TEMAS Y PERSISTENCIA ==========
function applyTheme(theme) {
    // Siempre modo claro
    document.body.classList.remove('dark-mode');
    localStorage.setItem('ram_theme', 'light');
}

function initTheme() {
    applyTheme('light');
    const themeSwitch = document.getElementById('themeSwitch');
    if (themeSwitch) {
        themeSwitch.checked = false;
        themeSwitch.addEventListener('change', () => {
            applyTheme('light');
            themeSwitch.checked = false;
        });
    }
}

// ========== AUTO REFRESH ==========
function toggleAutoRefresh() {
    autoRefreshEnabled = !autoRefreshEnabled;
    const btn = document.getElementById('toggleAutoRefresh');
    if (btn) {
        btn.innerHTML = autoRefreshEnabled ? '<i class="fas fa-pause"></i> Pausar' : '<i class="fas fa-play"></i> Reanudar';
        btn.classList.toggle('btn-info', autoRefreshEnabled);
        btn.classList.toggle('btn-secondary', !autoRefreshEnabled);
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
    if (!document.getElementById('toggleAutoRefresh')) {
        const container = document.querySelector('#refreshBtn')?.parentElement;
        if (container) {
            const btn = document.createElement('button');
            btn.id = 'toggleAutoRefresh';
            btn.className = 'btn btn-info ms-2';
            btn.innerHTML = '<i class="fas fa-pause"></i> Pausar';
            btn.onclick = toggleAutoRefresh;
            container.appendChild(btn);
        }
    }
    document.getElementById('exportExcelBtn')?.addEventListener('click', exportToExcel);
    document.getElementById('aiAnalysisBtn')?.addEventListener('click', showAIAnalysis);
    document.getElementById('retryBtn')?.addEventListener('click', () => loadData());
    document.getElementById('equipmentSelect')?.addEventListener('change', (e) => { selectedEquipment = e.target.value; loadData(); setTimeout(syncFloatingHeart, 200); });
    document.getElementById('periodSelect')?.addEventListener('change', () => { selectedPeriod = document.getElementById('periodSelect').value; loadData(); setTimeout(syncFloatingHeart, 200); });
    document.getElementById('refreshBtn')?.addEventListener('click', () => loadData());
    setTimeout(() => {
        initCharts();
        initTheme();
        loadTargetsConfig();
        initTargetsModal();
        if (typeof DraggableFloatingHeart !== 'undefined' && document.getElementById('floatingHeartIcon')) {
            window.draggableHeart = new DraggableFloatingHeart();
        }
        loadData();
        startAutoRefresh();
        setTimeout(syncFloatingHeart, 500);
    }, 100);
});