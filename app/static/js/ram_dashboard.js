// Variables globales
let mtbfChart, availabilityChart, healthChart, paretoChart;
let refreshInterval;
let selectedEquipment = '';
let selectedPeriod = 'all';

// Inicializar gráficos vacíos
function initCharts() {
    const ctxMtbf = document.getElementById('mtbfChart').getContext('2d');
    mtbfChart = new Chart(ctxMtbf, {
        type: 'bar',
        data: { labels: [], datasets: [{ label: 'MTBF (h)', data: [], backgroundColor: '#36A2EB' }] },
        options: { responsive: true, maintainAspectRatio: true }
    });

    const ctxAvail = document.getElementById('availabilityChart').getContext('2d');
    availabilityChart = new Chart(ctxAvail, {
        type: 'bar',
        data: { labels: [], datasets: [{ label: 'Disponibilidad (%)', data: [], backgroundColor: '#4BC0C0' }] }
    });

    const ctxHealth = document.getElementById('healthChart').getContext('2d');
    healthChart = new Chart(ctxHealth, {
        type: 'radar',
        data: { labels: [], datasets: [{ label: 'Health Score', data: [], backgroundColor: 'rgba(255,99,132,0.2)', borderColor: '#FF6384' }] }
    });

    const ctxPareto = document.getElementById('paretoChart').getContext('2d');
    paretoChart = new Chart(ctxPareto, {
        type: 'bar',
        data: { labels: [], datasets: [{ label: 'Frecuencia', data: [], backgroundColor: '#FFCE56' }] }
    });
}

// Cargar datos desde el endpoint y actualizar gráficos
async function loadData() {
    try {
        const response = await fetch('/ram-dashboard/data');
        const data = await response.json();

        // Filtrar por equipo si se seleccionó
        let filtered = data;
        if (selectedEquipment) {
            filtered = data.filter(d => d.equipment_id == selectedEquipment);
        }
        // Calcular promedios
        const avgMtbf = filtered.reduce((acc, d) => acc + d.mtbf, 0) / (filtered.length || 1);
        const avgMttr = filtered.reduce((acc, d) => acc + d.mttr, 0) / (filtered.length || 1);
        const avgAvail = filtered.reduce((acc, d) => acc + d.availability, 0) / (filtered.length || 1);
        const avgHealth = filtered.reduce((acc, d) => acc + d.health_score, 0) / (filtered.length || 1);
        document.getElementById('avgMtbf').innerText = avgMtbf.toFixed(0) + ' h';
        document.getElementById('avgMttr').innerText = avgMttr.toFixed(1) + ' h';
        document.getElementById('avgAvailability').innerText = avgAvail.toFixed(1) + '%';
        document.getElementById('avgHealth').innerText = avgHealth.toFixed(0);

        // Gráficos
        const labels = filtered.map(d => d.code);
        mtbfChart.data.labels = labels;
        mtbfChart.data.datasets[0].data = filtered.map(d => d.mtbf);
        mtbfChart.update();

        availabilityChart.data.labels = labels;
        availabilityChart.data.datasets[0].data = filtered.map(d => d.availability);
        availabilityChart.update();

        healthChart.data.labels = labels;
        healthChart.data.datasets[0].data = filtered.map(d => d.health_score);
        healthChart.update();

        // Si hay un equipo seleccionado, cargar detalles adicionales (Pareto, historial)
        if (selectedEquipment && filtered.length === 1) {
            loadEquipmentDetail(selectedEquipment);
        } else {
            // Limpiar Pareto e historial
            if (paretoChart) {
                paretoChart.data.labels = [];
                paretoChart.data.datasets[0].data = [];
                paretoChart.update();
            }
            document.getElementById('failuresTable').querySelector('tbody').innerHTML = '';
        }
        document.getElementById('lastUpdate').innerText = new Date().toLocaleTimeString();
    } catch (err) {
        console.error('Error cargando datos:', err);
    }
}

async function loadEquipmentDetail(equipmentId) {
    try {
        const response = await fetch(`/ram-dashboard/equipment/${equipmentId}`);
        const data = await response.json();
        if (data.error) return;

        // Pareto de tipos de falla
        if (data.pareto_failure_types && data.pareto_failure_types.length) {
            const labels = data.pareto_failure_types.map(p => p.tipo);
            const values = data.pareto_failure_types.map(p => p.count);
            paretoChart.data.labels = labels;
            paretoChart.data.datasets[0].data = values;
            paretoChart.update();
        } else {
            paretoChart.data.labels = [];
            paretoChart.data.datasets[0].data = [];
            paretoChart.update();
        }

        // Historial de fallas
        const tbody = document.getElementById('failuresTable').querySelector('tbody');
        tbody.innerHTML = '';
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
    } catch (err) {
        console.error('Error cargando detalle:', err);
    }
}

// Configurar actualización periódica (cada 30 segundos)
function startAutoRefresh() {
    if (refreshInterval) clearInterval(refreshInterval);
    refreshInterval = setInterval(loadData, 30000);
}

// Eventos UI
document.addEventListener('DOMContentLoaded', () => {
    document.getElementById('equipmentSelect').addEventListener('change', (e) => {
        selectedEquipment = e.target.value;
        loadData();
    });
    document.getElementById('periodSelect').addEventListener('change', (e) => {
        selectedPeriod = e.target.value;
        // Aquí podrías pasar el período al backend; por ahora solo refrescamos
        loadData();
    });
    document.getElementById('refreshBtn').addEventListener('click', () => loadData());

    initCharts();
    loadData();
    startAutoRefresh();
});