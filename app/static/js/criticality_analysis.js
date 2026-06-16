// Variables globales para almacenar el último resultado
let ultimoReporte = '';
let equipmentData = {}; // Asegurar que equipmentData esté definido

function formatearMonto(valor) {
    if (valor === null || valor === undefined || isNaN(valor)) return 'N/A';
    return '$ ' + valor.toLocaleString('es-MX', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function formatearNumero(valor, decimales = 1) {
    if (valor === null || valor === undefined || isNaN(valor)) return 'N/A';
    return Number(valor).toFixed(decimales);
}

// Inicializar el análisis (se llama desde el template)
function initCriticalityAnalysis() {
    const calculateBtn = document.getElementById('calculateBtn');
    const exportBtn = document.getElementById('exportBtn');

    if (!calculateBtn) {
        console.error('Botón calcular no encontrado');
        return;
    }

    calculateBtn.addEventListener('click', function() {
        console.log('Botón calcular clickeado');

        // ============================================
        // 1. OBTENER VALORES CON MANEJO DE NULOS
        // ============================================
        const crInput = document.getElementById('cr');
        const csInput = document.getElementById('cs');
        const rulInput = document.getElementById('rul');
        const newLifeInput = document.getElementById('new_life');
        const umbralInput = document.getElementById('umbral');
        const fundsSelect = document.getElementById('funds');
        const riskSelect = document.getElementById('risk');

        // Valores con manejo de nulos
        const cr = parseFloat(crInput?.value) || 0;
        const cs = parseFloat(csInput?.value) || 0;
        let rul = parseFloat(rulInput?.value) || 0;
        const newLife = parseFloat(newLifeInput?.value) || 0;
        const funds = fundsSelect?.value || 'adequate';
        const risk = riskSelect?.value || 'low';
        const umbralPorcentaje = parseFloat(umbralInput?.value) || 70;
        const umbralDecimal = umbralPorcentaje / 100;

        // ============================================
        // 2. DATOS DEL EQUIPO CON MANEJO DE NULOS
        // ============================================
        const criticality = equipmentData?.criticality || 'C';
        const criticalityText = criticality === 'A' ? 'Crítico' : (criticality === 'B' ? 'Importante' : 'Prescindible');
        const availability = equipmentData?.availability_level || 'No definida';
        const maintenanceModel = equipmentData?.maintenance_model || 'No definido';
        const equipmentCost = equipmentData?.equipment_cost_mxn || 0;
        const repairCost = equipmentData?.repair_cost_mxn || 0;
        const downtimeCost = equipmentData?.downtime_cost_mxn || 0;

        // ============================================
        // 3. VALIDACIONES Y MENSAJES DE ADVERTENCIA
        // ============================================
        let warnings = [];

        // Validar CR
        if (cr <= 0) {
            warnings.push('⚠️ Costo de Reparación (CR) no especificado o es cero. Usando valor por defecto 0.');
        }

        // Validar CS
        if (cs <= 0) {
            warnings.push('⚠️ Costo de Sustitución (CS) no especificado o es cero. Usando valor por defecto 0.');
        }

        // Validar RUL
        let obsolescencia = false;
        let rulEffective = rul;
        if (rulEffective <= 0) {
            obsolescencia = true;
            rulEffective = 0.001;
            warnings.push('⚠️ Vida Útil Remanente (RUL) no especificada o es cero. El equipo se considera obsoleto.');
        }

        // Validar vida útil nueva
        let newLifeEffective = newLife;
        if (newLifeEffective <= 0) {
            newLifeEffective = 0.001;
            warnings.push('⚠️ Vida útil del equipo nuevo no especificada. Usando valor mínimo para cálculos.');
        }

        // ============================================
        // 4. CÁLCULOS CON MANEJO DE DIVISIÓN POR CERO
        // ============================================
        let car = null, cas = null;
        let carText = 'No se puede calcular (RUL no válido)';
        let casText = 'No se puede calcular (vida útil nueva no válida)';

        // Calcular CAR (Costo Anualizado de Reparación)
        if (!obsolescencia && rulEffective > 0 && cr > 0) {
            car = cr / rulEffective;
            carText = formatearMonto(car) + ' / año';
        } else if (obsolescencia) {
            carText = '⚠️ Equipo obsoleto (vida útil superada) → CAR no aplicable';
        } else if (cr <= 0) {
            carText = '⚠️ CR = 0 → CAR no calculable';
        }

        // Calcular CAS (Costo Anualizado de Sustitución)
        if (newLifeEffective > 0 && cs > 0) {
            cas = cs / newLifeEffective;
            casText = formatearMonto(cas) + ' / año';
        } else if (cs <= 0) {
            casText = '⚠️ CS = 0 → CAS no calculable';
        }

        // ============================================
        // 5. EXPLICACIÓN DE CÁLCULOS CON MANEJO DE NULOS
        // ============================================
        let explicacionCalculos = '';
        if (!obsolescencia && car !== null && cas !== null) {
            explicacionCalculos = `
EXPLICACIÓN DE CÁLCULOS:
• CAR (Costo Anualizado de Reparación) = CR / RUL = ${formatearMonto(cr)} / ${rul} años = ${carText}
  → Distribuye el costo de reparación entre los años de vida útil restante.

• CAS (Costo Anualizado de Sustitución) = CS / Vida útil nueva = ${formatearMonto(cs)} / ${newLife} años = ${casText}
  → Distribuye el costo del equipo nuevo entre toda su vida útil esperada.

• Umbral de sustitución: Si CR > ${umbralPorcentaje}% de CS, se recomienda sustituir.
  ${cs > 0 ? (cr > cs * umbralDecimal ? `✓ Se cumple: ${formatearMonto(cr)} > ${umbralPorcentaje}% de ${formatearMonto(cs)}` : `✗ No se cumple: ${formatearMonto(cr)} ≤ ${umbralPorcentaje}% de ${formatearMonto(cs)}`) : '⚠️ CS = 0, no se puede evaluar umbral'}
`;
        } else {
            explicacionCalculos = `
⚠️ No se puede calcular la comparación CAR vs CAS por datos insuficientes.
• CR: ${formatearMonto(cr)}
• CS: ${formatearMonto(cs)}
• RUL: ${rul} años ${obsolescencia ? '(obsoleto)' : ''}
• Vida útil nueva: ${newLife} años
`;
        }

        // ============================================
        // 6. DECISIÓN ECONÓMICA CON MANEJO DE NULOS
        // ============================================
        let economicDecision = '';
        let economicColor = '';
        let umbralActivo = false;

        if (cs > 0 && cr > 0 && cr > cs * umbralDecimal) {
            umbralActivo = true;
            economicDecision = `Sustitución por umbral (CR > ${umbralPorcentaje}% de CS)`;
            economicColor = 'danger';
        } else if (!obsolescencia && car !== null && cas !== null) {
            if (car < cas) {
                economicDecision = 'Reparar (CAR menor)';
                economicColor = 'success';
            } else if (cas < car) {
                economicDecision = 'Sustituir (CAS menor)';
                economicColor = 'danger';
            } else {
                economicDecision = 'Indiferente (CAR ≈ CAS)';
                economicColor = 'secondary';
            }
        } else if (obsolescencia) {
            economicDecision = 'Sustitución recomendada por obsolescencia';
            economicColor = 'danger';
        } else if (cr <= 0 && cs <= 0) {
            economicDecision = '⚠️ Datos insuficientes (CR y CS no especificados)';
            economicColor = 'secondary';
        } else {
            economicDecision = 'Datos insuficientes para comparar';
            economicColor = 'secondary';
        }

        // ============================================
        // 7. FACTORES CUALITATIVOS Y RECOMENDACIÓN
        // ============================================
        let qualitativeRecommendation = '';
        let finalRecommendation = '';

        if (umbralActivo) {
            finalRecommendation = `✅ RECOMENDACIÓN: SUSTITUIR (CR > ${umbralPorcentaje}% de CS)`;
            qualitativeRecommendation = `⚠️ Umbral de sustitución activado (${umbralPorcentaje}%).`;
        } else if (criticality === 'A') {
            qualitativeRecommendation = '⚠️ Equipo CRÍTICO para la operación.';
            if (obsolescencia) {
                finalRecommendation = '✅ RECOMENDACIÓN: SUSTITUIR INMEDIATAMENTE (equipo obsoleto y crítico).';
            } else if (cas !== null && car !== null && cas < car) {
                finalRecommendation = '✅ RECOMENDACIÓN: SUSTITUIR (crítico + CAS menor).';
            } else if (cas !== null && car !== null && car < cas) {
                finalRecommendation = '✅ RECOMENDACIÓN: REPARAR (crítico + CAR menor).';
            } else {
                finalRecommendation = '⚠️ RECOMENDACIÓN: EVALUAR PROYECTO DE REEMPLAZO.';
            }
        } else if (criticality === 'B') {
            qualitativeRecommendation = '📌 Equipo IMPORTANTE.';
            if (obsolescencia) {
                finalRecommendation = '⚠️ RECOMENDACIÓN: PLANIFICAR SUSTITUCIÓN a mediano plazo.';
            } else if (risk === 'high') {
                qualitativeRecommendation += ' Alto riesgo de falla.';
                if (cas !== null && car !== null && cas < car) {
                    finalRecommendation = '✅ RECOMENDACIÓN: SUSTITUIR.';
                } else {
                    finalRecommendation = '⚠️ RECOMENDACIÓN: Reparar y monitorear.';
                }
            } else {
                qualitativeRecommendation += ' Bajo riesgo de falla.';
                if (car !== null && cas !== null && car < cas) {
                    finalRecommendation = '✅ RECOMENDACIÓN: REPARAR.';
                } else if (car !== null && cas !== null && cas < car) {
                    finalRecommendation = '📌 RECOMENDACIÓN: Evaluar sustitución a futuro.';
                } else {
                    finalRecommendation = '📌 RECOMENDACIÓN: Reparar y mantener.';
                }
            }
        } else {
            qualitativeRecommendation = '🔧 Equipo PRESCINDIBLE.';
            if (obsolescencia) {
                finalRecommendation = '📌 RECOMENDACIÓN: Operar hasta falla (correctivo).';
            } else if (car !== null && cas !== null && car < cas) {
                finalRecommendation = '✅ RECOMENDACIÓN: REPARAR.';
            } else if (car !== null && cas !== null && cas < car) {
                finalRecommendation = '📌 RECOMENDACIÓN: Evaluar sustitución.';
            } else {
                finalRecommendation = '📌 RECOMENDACIÓN: Mantenimiento correctivo.';
            }
        }

        const fundsText = (funds === 'adequate') ? 'Fondos adecuados disponibles' : 'Fondos limitados';
        const fundsRecommendation = (funds === 'adequate') ? 'Se puede considerar inversión en sustitución.' : 'Priorizar reparaciones mientras se gestiona presupuesto.';

        // ============================================
        // 8. GENERAR REPORTE (con manejo de nulos)
        // ============================================
        const fecha = new Date().toLocaleString('es-MX');
        const equipoInfo = `EQUIPO: ${equipmentData?.code || 'N/A'} - ${equipmentData?.name || 'N/A'}\nCriticidad: ${criticalityText}\nModelo: ${maintenanceModel}\nDisponibilidad: ${availability}`;
        const costosInfo = `COSTOS:\n• Costo equipo: ${formatearMonto(equipmentCost)}\n• Costo reparación (estimado): ${formatearMonto(repairCost)}\n• Valor hora parada: ${formatearMonto(downtimeCost)}\n• CR: ${formatearMonto(cr)}\n• CS: ${formatearMonto(cs)}\n• RUL: ${rul} años ${obsolescencia ? '(obsoleto)' : ''}\n• Vida útil nueva: ${newLife} años`;
        const analisisEconomico = `ANÁLISIS ECONÓMICO:\n• CAR: ${carText}\n• CAS: ${casText}\n• Decisión: ${economicDecision}`;
        const advertencias = warnings.length > 0 ? `\n⚠️ ADVERTENCIAS:\n${warnings.map(w => `• ${w}`).join('\n')}` : '';
        const factoresCualitativos = `FACTORES CUALITATIVOS:\n• Criticidad: ${criticalityText}\n• Riesgo: ${risk === 'high' ? 'Alto' : 'Bajo'}\n• Fondos: ${fundsText} → ${fundsRecommendation}\n• ${qualitativeRecommendation}`;
        const recomendacionFinal = `RECOMENDACIÓN FINAL:\n${finalRecommendation}\n\nPlan de acción sugerido:\n${finalRecommendation.includes('SUSTITUIR') ? '- Cotizar nuevo equipo.\n- Programar instalación.\n- Gestionar presupuesto.' : '- Programar reparación.\n- Realizar seguimiento.\n- Actualizar plan preventivo.'}\n\nEste análisis es una guía. Decisión final debe ser aprobada por supervisor.`;

        const reporte = `
===========================================
 ANÁLISIS DE DECISIÓN REPARAR vs SUSTITUIR
         (Método CAR/CAS)
===========================================
Fecha: ${fecha}
${equipoInfo}
${costosInfo}
${analisisEconomico}
${explicacionCalculos}
${advertencias}
${factoresCualitativos}
${recomendacionFinal}
===========================================
        `;
        ultimoReporte = reporte;

        // ============================================
        // 9. GRÁFICOS CON MANEJO DE NULOS
        // ============================================
        const ctxBar = document.getElementById('carCasChart');
        if (ctxBar) {
            const context = ctxBar.getContext('2d');
            if (window.carCasChartInstance) window.carCasChartInstance.destroy();
            let carValue = (car !== null && !obsolescencia && car > 0) ? car : 0;
            let casValue = (cas !== null && cas > 0) ? cas : 0;
            window.carCasChartInstance = new Chart(context, {
                type: 'bar',
                data: {
                    labels: ['Costo Anualizado (MXN/año)'],
                    datasets: [
                        { label: 'Reparar (CAR)', data: [carValue], backgroundColor: 'rgba(54, 162, 235, 0.6)', borderColor: 'rgba(54, 162, 235, 1)', borderWidth: 1 },
                        { label: 'Sustituir (CAS)', data: [casValue], backgroundColor: 'rgba(255, 99, 132, 0.6)', borderColor: 'rgba(255, 99, 132, 1)', borderWidth: 1 }
                    ]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: true,
                    scales: { y: { beginAtZero: true, title: { display: true, text: 'MXN / año' } } },
                    plugins: { tooltip: { callbacks: { label: (ctx) => ctx.dataset.label + ': ' + formatearMonto(ctx.raw) } } }
                }
            });
        }

        const ctxRadar = document.getElementById('factoresChart');
        if (ctxRadar) {
            const context = ctxRadar.getContext('2d');
            if (window.factoresChartInstance) window.factoresChartInstance.destroy();
            let criticidadVal = criticality === 'A' ? 5 : (criticality === 'B' ? 3 : 1);
            let riesgoVal = risk === 'high' ? 5 : 1;
            let fondosVal = funds === 'adequate' ? 5 : 2;
            let obsolescenciaVal = obsolescencia ? 5 : 1;
            window.factoresChartInstance = new Chart(context, {
                type: 'radar',
                data: {
                    labels: ['Criticidad', 'Riesgo de falla', 'Fondos disponibles', 'Obsolescencia'],
                    datasets: [{ label: 'Nivel de impacto (1=bajo, 5=alto)', data: [criticidadVal, riesgoVal, fondosVal, obsolescenciaVal], backgroundColor: 'rgba(255, 206, 86, 0.2)', borderColor: 'rgba(255, 206, 86, 1)', pointBackgroundColor: 'rgba(255, 206, 86, 1)', pointBorderColor: '#fff', borderWidth: 2 }]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: true,
                    scales: { r: { beginAtZero: true, max: 5, ticks: { stepSize: 1 } } },
                    plugins: { tooltip: { callbacks: { label: (ctx) => ctx.label + ': ' + ctx.raw + ' / 5' } } }
                }
            });
        }

        // ============================================
        // 10. MOSTRAR RESULTADOS
        // ============================================
        const resultadoDiv = document.getElementById('resultadoAnalisis');
        const analisisTexto = document.getElementById('analisisTexto');
        if (resultadoDiv && analisisTexto) {
            // Generar mensaje de advertencia si hay warnings
            const warningHtml = warnings.length > 0
                ? `<div class="alert alert-warning mt-2"><i class="fas fa-exclamation-triangle"></i> <strong>Advertencias:</strong><br>${warnings.map(w => `• ${w}`).join('<br>')}</div>`
                : '';

            analisisTexto.innerHTML = `
                ${warningHtml}
                <h6>Resultados del análisis económico:</h6>
                <ul>
                    <li><strong>CAR:</strong> ${carText}</li>
                    <li><strong>CAS:</strong> ${casText}</li>
                    <li><strong>Decisión económica:</strong> <span class="text-${economicColor}">${economicDecision}</span></li>
                    ${cr > 0 && cs > 0 ? `<li><strong>Relación CR/CS:</strong> ${((cr/cs)*100).toFixed(1)}% (umbral: ${umbralPorcentaje}%)</li>` : ''}
                </ul>
                <h6 class="mt-3">Factores cualitativos:</h6>
                <ul>
                    <li><strong>Criticidad:</strong> ${criticalityText}</li>
                    <li><strong>Riesgo de falla:</strong> ${risk === 'high' ? 'Alto' : 'Bajo'}</li>
                    <li><strong>Disponibilidad de fondos:</strong> ${fundsText}</li>
                    <li>${qualitativeRecommendation}</li>
                </ul>
                <h6 class="mt-3 text-primary">Recomendación final:</h6>
                <p class="fw-bold">${finalRecommendation}</p>
                <hr>
                <button id="copyReportBtn" class="btn btn-sm btn-secondary">📋 Copiar reporte completo</button>
                <small class="text-muted ms-2">El reporte detallado se puede copiar o guardar con el botón "Guardar análisis".</small>
            `;
            resultadoDiv.style.display = 'block';

            // Ajustar tamaño de gráficos
            setTimeout(() => {
                if (window.carCasChartInstance) window.carCasChartInstance.resize();
                if (window.factoresChartInstance) window.factoresChartInstance.resize();
            }, 100);

            if (exportBtn) exportBtn.disabled = false;
        }

        // ============================================
        // 11. BOTÓN COPIAR REPORTE
        // ============================================
        document.getElementById('copyReportBtn').addEventListener('click', () => {
            navigator.clipboard.writeText(ultimoReporte).then(() => {
                const btn = document.getElementById('copyReportBtn');
                const originalText = btn.innerHTML;
                btn.innerHTML = '✅ ¡Copiado!';
                setTimeout(() => { btn.innerHTML = originalText; }, 2000);
            }).catch(() => {
                alert('No se pudo copiar. Selecciona el texto manualmente.');
            });
        });
    });

    // ============================================
    // 12. BOTÓN EXPORTAR
    // ============================================
    if (exportBtn) {
        exportBtn.addEventListener('click', () => {
            if (!ultimoReporte) return;
            const blob = new Blob([ultimoReporte], { type: 'text/plain;charset=utf-8' });
            const link = document.createElement('a');
            const url = URL.createObjectURL(blob);
            link.href = url;
            link.download = `analisis_${equipmentData?.code || 'equipo'}_${new Date().toISOString().slice(0,19)}.txt`;
            document.body.appendChild(link);
            link.click();
            document.body.removeChild(link);
            URL.revokeObjectURL(url);
        });
    }

    // ============================================
    // 13. VALIDACIÓN EN TIEMPO REAL DE CAMPOS
    // ============================================
    // Marcar campos vacíos con un borde de advertencia
    ['cr', 'cs', 'rul', 'new_life'].forEach(id => {
        const el = document.getElementById(id);
        if (el) {
            el.addEventListener('input', function() {
                const val = parseFloat(this.value);
                if (this.value.trim() === '' || isNaN(val) || val <= 0) {
                    this.classList.add('border-warning');
                } else {
                    this.classList.remove('border-warning');
                }
            });
        }
    });
}

console.log('✅ Análisis CAR/CAS inicializado con manejo de datos nulos');