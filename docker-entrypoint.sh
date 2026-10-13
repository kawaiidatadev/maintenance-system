#!/bin/bash
set -e

# ================================================================
# CONFIGURACIÓN DE COLORES PARA OUTPUT
# ================================================================
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

echo -e "${BLUE}=========================================${NC}"
echo -e "${BLUE}🚀 INICIANDO SISTEMA DE MANTENIMIENTO${NC}"
echo -e "${BLUE}=========================================${NC}"

# ================================================================
# 1. ESPERAR A QUE MYSQL ESTÉ LISTO (con timeout)
# ================================================================
echo -e "${YELLOW}⏳ Esperando a que MySQL esté disponible...${NC}"

MAX_RETRIES=30
RETRY_COUNT=0
while ! nc -z db 3306 2>/dev/null; do
    RETRY_COUNT=$((RETRY_COUNT + 1))
    if [ $RETRY_COUNT -ge $MAX_RETRIES ]; then
        echo -e "${RED}❌ Error: MySQL no disponible después de $MAX_RETRIES intentos.${NC}"
        exit 1
    fi
    echo "   MySQL no está listo, esperando 3 segundos... (intento $RETRY_COUNT/$MAX_RETRIES)"
    sleep 3
done

echo -e "${GREEN}✅ MySQL está listo${NC}"
sleep 3

# ================================================================
# 2. INICIALIZAR BASE DE DATOS CON init_db.py
# ================================================================
echo -e "${BLUE}🔄 Ejecutando inicialización completa...${NC}"
python init_db.py

if [ $? -ne 0 ]; then
    echo -e "${RED}❌ Falló la inicialización. Abortando.${NC}"
    exit 1
fi

# ================================================================
# 3. INICIAR LA APLICACIÓN
# ================================================================
echo -e "${GREEN}=========================================${NC}"
echo -e "${GREEN}🚀 Sistema listo. Iniciando aplicación...${NC}"
echo -e "${GREEN}=========================================${NC}"

exec python run.py