// ============================================
// RAM DASHBOARD - JavaScript definitivo (CORREGIDO)
// ============================================

// Valores objetivo para líneas de meta
const MTBF_TARGET = 500;        // horas
const AVAILABILITY_TARGET = 95; // %

let mtbfChart, availabilityChart, healthChart, paretoChart, bathtubChart;
let refreshInterval;
let selectedEquipment = '';
let selectedPeriod = 'all';
let darkMode = false;
let chartsInitialized = false;
let autoRefreshEnabled = true;
let currentFullData = []; // Guardar todos los datos para exportaciones y análisis

// Paletas de colores para modo claro/oscuro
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

// Destruir gráficos existentes
function destroyCharts() {
    if (mtbfChart) { mtbfChart.destroy(); mtbfChart = null; }
    if (availabilityChart) { availabilityChart.destroy(); availabilityChart = null; }
    if (healthChart) { healthChart.destroy(); healthChart = null; }
    if (paretoChart) { paretoChart.destroy(); paretoChart = null; }
    if (bathtubChart) { bathtubChart.destroy(); bathtubChart = null; }
    chartsInitialized = false;
}

// Inicializar todos los gráficos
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

// ========== FUNCIONES PARA MEJORAS DEL DASHBOARD ==========

// Actualizar estado general de la flota
function updateFleetStatus(data) {
    const total = data.length;
    if (total === 0) return;
    const good = data.filter(d => d.availability >= 95).length;
    const warning = data.filter(d => d.availability >= 90 && d.availability < 95).length;
    const critical = data.filter(d => d.availability < 90).length;
    const fleetStatusText = document.getElementById('fleetStatusText');
    const fleetStatusDiv = document.getElementById('fleetStatus');
    if (fleetStatusText) {
        fleetStatusText.innerHTML = `${good} equipos con disponibilidad excelente, ${warning} con desempeño aceptable, ${critical} críticos.`;
    }
    if (fleetStatusDiv) {
        let alertClass = 'alert-success';
        if (critical > 0) alertClass = 'alert-danger';
        else if (warning > 0) alertClass = 'alert-warning';
        fleetStatusDiv.className = `alert ${alertClass} mb-3`;
    }
}

// Actualizar rankings y equipos críticos
// Actualizar rankings y equipos críticos
function updateRankings(data) {
    const sorted = [...data].sort((a, b) => b.health_score - a.health_score);
    const top5 = sorted.slice(0, 5);
    const worst5 = sorted.slice(-5).reverse();
    const critical = data.filter(d => d.health_score < 50);

    const topTable = document.getElementById('topEquipmentsBody');
    const worstTable = document.getElementById('worstEquipmentsBody');
    const criticalTable = document.getElementById('criticalEquipmentsBody');

    if (topTable) {
        if (top5.length) {
            topTable.innerHTML = top5.map(eq => `<tr><td><strong>${eq.code}</strong></td><td>${eq.health_score}</td></tr>`).join('');
        } else {
            topTable.innerHTML = '<tr><td colspan="2">No hay datos</td></tr>';
        }
    }

    if (worstTable) {
        if (worst5.length) {
            worstTable.innerHTML = worst5.map(eq => `<tr><td><strong>${eq.code}</strong></td><td class="text-danger">${eq.health_score}</td></tr>`).join('');
        } else {
            worstTable.innerHTML = '<tr><td colspan="2">No hay datos</td></tr>';
        }
    }

    if (criticalTable) {
        if (critical.length > 0) {
            criticalTable.innerHTML = critical.map(eq => `<tr><td><strong>${eq.code}</strong></td><td class="text-danger">${eq.health_score}</td><td>${eq.mtbf} h</td><td>${eq.availability}%</td></tr>`).join('');
        } else {
            criticalTable.innerHTML = '<tr><td colspan="4" class="text-center text-muted">No hay equipos críticos</td></tr>';
        }
    }
}

// Generar insights automáticos
function generateInsights(data, avgMtbf, prevAvgMtbf, avgAvail, prevAvgAvail, filtered, paretoTypes) {
    const insights = [];
    if (prevAvgMtbf && avgMtbf) {
        const change = ((avgMtbf - prevAvgMtbf) / prevAvgMtbf) * 100;
        if (Math.abs(change) > 10) {
            insights.push(`El MTBF global ${change > 0 ? 'aumentó' : 'disminuyó'} ${Math.abs(change).toFixed(1)}% respecto al período anterior.`);
        }
    }
    if (prevAvgAvail && avgAvail) {
        const change = ((avgAvail - prevAvgAvail) / prevAvgAvail) * 100;
        if (Math.abs(change) > 5) {
            insights.push(`La disponibilidad global ${change > 0 ? 'mejoró' : 'empeoró'} ${Math.abs(change).toFixed(1)}%.`);
        }
    }
    if (filtered.length) {
        const worst = filtered.reduce((a, b) => a.health_score < b.health_score ? a : b);
        insights.push(`El equipo <strong>${worst.code}</strong> presenta el peor Health Score (${worst.health_score} puntos). Requiere atención prioritaria.`);
    }
    if (paretoTypes && paretoTypes.length >= 2) {
        const topTwo = paretoTypes.slice(0, 2);
        insights.push(`El ${topTwo.map(t => t.tipo).join(' y ')} representan más del 50% de las fallas.`);
    }
    if (filtered.length) {
        const maxDowntime = filtered.reduce((a, b) => a.total_downtime > b.total_downtime ? a : b);
        if (maxDowntime && maxDowntime.total_downtime > 0) {
            insights.push(`El equipo con mayor tiempo de paro acumulado es <strong>${maxDowntime.code}</strong> (${maxDowntime.total_downtime} horas).`);
        }
    }
    if (insights.length === 0) insights.push('No hay cambios significativos en los indicadores principales.');

    const container = document.getElementById('insightsContainer');
    if (container) {
        container.innerHTML = `<ul class="mb-0">${insights.map(i => `<li>${i}</li>`).join('')}</ul>`;
    }
}

// Actualizar filtros activos en UI
function updateActiveFiltersUI() {
    const eqSelect = document.getElementById('equipmentSelect');
    const selectedText = eqSelect?.options[eqSelect.selectedIndex]?.text || 'Todos los equipos';
    const periodText = {
        'all': 'Todo el historial',
        '12m': 'Últimos 12 meses',
        '6m': 'Últimos 6 meses',
        '90d': 'Últimos 90 días'
    }[selectedPeriod] || 'Todo el historial';
    const activeSpan = document.querySelector('#activeFilters span');
    if (activeSpan) activeSpan.innerHTML = `${selectedText} | ${periodText}`;
}

// Exportar a Excel (CSV)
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

// ========== FUNCIÓN PRINCIPAL loadData CORREGIDA ==========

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

        let filtered = data;
        if (selectedEquipment) filtered = data.filter(d => d.equipment_id == selectedEquipment);

        // ========== CÁLCULO DE PROMEDIOS CORREGIDO ==========
        let currentMtbfSum = 0, prevMtbfSum = 0, mtbfCount = 0;
        let currentAvailSum = 0, prevAvailSum = 0, availCount = 0;
        let currentHealthSum = 0, prevHealthSum = 0, healthCount = 0;

        filtered.forEach(d => {
            // MTBF
            if (d.mtbf && typeof d.mtbf === 'number') {
                currentMtbfSum += d.mtbf;
                mtbfCount++;
            }
            if (d.mtbf_prev && typeof d.mtbf_prev === 'number') {
                prevMtbfSum += d.mtbf_prev;
            }
            // Disponibilidad
            if (d.availability && typeof d.availability === 'number') {
                currentAvailSum += d.availability;
                availCount++;
            }
            if (d.availability_prev && typeof d.availability_prev === 'number') {
                prevAvailSum += d.availability_prev;
            }
            // Health Score
            if (d.health_score && typeof d.health_score === 'number') {
                currentHealthSum += d.health_score;
                healthCount++;
            }
            if (d.health_prev && typeof d.health_prev === 'number') {
                prevHealthSum += d.health_prev;
            }
        });

        // Calcular promedios actuales
        const avgMtbf = mtbfCount > 0 ? currentMtbfSum / mtbfCount : 0;
        const avgAvail = availCount > 0 ? currentAvailSum / availCount : 0;
        const avgHealth = healthCount > 0 ? currentHealthSum / healthCount : 0;

        // Calcular promedios anteriores (solo si hay datos)
        const hasPrevMtbf = prevMtbfSum > 0 && mtbfCount > 0;
        const hasPrevAvail = prevAvailSum > 0 && availCount > 0;
        const hasPrevHealth = prevHealthSum > 0 && healthCount > 0;

        const prevAvgMtbf = hasPrevMtbf ? prevMtbfSum / mtbfCount : null;
        const prevAvgAvail = hasPrevAvail ? prevAvailSum / availCount : null;
        const prevAvgHealth = hasPrevHealth ? prevHealthSum / healthCount : null;

        // Calcular tendencias (solo si hay datos anteriores)
        const mtbfChange = (hasPrevMtbf && avgMtbf) ? ((avgMtbf - prevAvgMtbf) / prevAvgMtbf * 100).toFixed(1) : 0;
        const availChange = (hasPrevAvail && avgAvail) ? ((avgAvail - prevAvgAvail) / prevAvgAvail * 100).toFixed(1) : 0;
        const healthChange = (hasPrevHealth && avgHealth) ? ((avgHealth - prevAvgHealth) / prevAvgHealth * 100).toFixed(1) : 0;

        // ========== ACTUALIZAR HTML DE KPIs ==========
        const avgMtbfEl = document.getElementById('avgMtbf');
        const mtbfTrendEl = document.getElementById('mtbfTrend');
        if (avgMtbfEl) avgMtbfEl.innerText = avgMtbf.toFixed(0) + ' h';
        if (mtbfTrendEl) {
            if (hasPrevMtbf && avgMtbf) {
                mtbfTrendEl.innerHTML = avgMtbf >= prevAvgMtbf ?
                    `<span class="text-success"><i class="fas fa-arrow-up"></i> +${mtbfChange}%</span>` :
                    `<span class="text-danger"><i class="fas fa-arrow-down"></i> ${mtbfChange}%</span>`;
            } else {
                mtbfTrendEl.innerHTML = '<span class="text-muted">Sin datos previos</span>';
            }
        }

        const avgAvailEl = document.getElementById('avgAvailability');
        const availTrendEl = document.getElementById('availTrend');
        if (avgAvailEl) avgAvailEl.innerText = avgAvail.toFixed(1) + '%';
        if (availTrendEl) {
            if (hasPrevAvail && avgAvail) {
                availTrendEl.innerHTML = avgAvail >= prevAvgAvail ?
                    `<span class="text-success"><i class="fas fa-arrow-up"></i> +${availChange}%</span>` :
                    `<span class="text-danger"><i class="fas fa-arrow-down"></i> ${availChange}%</span>`;
            } else {
                availTrendEl.innerHTML = '<span class="text-muted">Sin datos previos</span>';
            }
        }

        const avgHealthEl = document.getElementById('avgHealth');
        const healthTrendEl = document.getElementById('healthTrend');
        if (avgHealthEl) avgHealthEl.innerText = avgHealth.toFixed(0);
        if (healthTrendEl) {
            if (hasPrevHealth && avgHealth) {
                healthTrendEl.innerHTML = avgHealth >= prevAvgHealth ?
                    `<span class="text-success"><i class="fas fa-arrow-up"></i> +${healthChange}%</span>` :
                    `<span class="text-danger"><i class="fas fa-arrow-down"></i> ${healthChange}%</span>`;
            } else {
                healthTrendEl.innerHTML = '<span class="text-muted">Sin datos previos</span>';
            }
        }

        // MTTR
        const avgMttrEl = document.getElementById('avgMttr');
        if (avgMttrEl) {
            const mttrSum = filtered.reduce((a, d) => a + (d.mttr || 0), 0);
            const mttrCount = filtered.filter(d => d.mttr).length;
            avgMttrEl.innerText = (mttrCount > 0 ? (mttrSum / mttrCount).toFixed(1) : '0') + ' h';
        }

        // ========== SEMAFORIZACIÓN DE TARJETAS KPI ==========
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

        // ========== ORDENAR GRÁFICOS ==========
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

        // ========== DETALLE Y CURVA DE BAÑERA ==========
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
            if (tbody) tbody.innerHTML = '<tr><td colspan="6" class="text-center text-muted">Seleccione un equipo para ver su historial</td></tr>';
        }

        // ========== NUEVAS ACTUALIZACIONES ==========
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
}

// Cargar detalle de un equipo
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
                tbody.innerHTML = '<tr><td colspan="6" class="text-center text-muted">No hay fallas registradas para este equipo</td></tr>';
            }
        }
    } catch (err) {
        console.error('Error cargando detalle:', err);
    }
}

// Cargar curva de bañera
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

// Aplicar tema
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

// Inicialización
document.addEventListener('DOMContentLoaded', () => {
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

    setTimeout(() => {
        initCharts();
        initTheme();
        loadData();
        startAutoRefresh();
    }, 100);

    const eqSelect = document.getElementById('equipmentSelect');
    if (eqSelect) eqSelect.addEventListener('change', (e) => { selectedEquipment = e.target.value; loadData(); });
    const periodSelect = document.getElementById('periodSelect');
    if (periodSelect) periodSelect.addEventListener('change', () => { selectedPeriod = periodSelect.value; loadData(); });
    const refreshBtn = document.getElementById('refreshBtn');
    if (refreshBtn) refreshBtn.addEventListener('click', () => loadData());

    const exportExcelBtn = document.getElementById('exportExcelBtn');
    if (exportExcelBtn) exportExcelBtn.addEventListener('click', exportToExcel);

    const retryBtn = document.getElementById('retryBtn');
    if (retryBtn) retryBtn.addEventListener('click', () => loadData());
});