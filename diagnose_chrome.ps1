#!/usr/bin/env pwsh
<#
.SYNOPSIS
  Diagnostico para problemas de conexion con Chrome en localhost:5002
#>

function Write-Color {
    param($Text, $Color = "White")
    Write-Host $Text -ForegroundColor $Color
}

# Colores para usar
$Green = "Green"
$Yellow = "Yellow"
$Red = "Red"
$Cyan = "Cyan"
$Gray = "Gray"
$White = "White"

Write-Color "`n======================================================" $Cyan
Write-Color "   DIAGNOSTICO DE CONEXION - LOCALHOST" $Cyan
Write-Color "======================================================" $Cyan

# ============================================================
# 1. VERIFICAR SI EL SERVIDOR ESTA CORRIENDO
# ============================================================
Write-Color "`n[1] Verificando servidor en puertos..." $Cyan

$puertos = @(5000, 5002, 8080)
$servidorActivo = $false

foreach ($puerto in $puertos) {
    try {
        $url = "http://localhost:$puerto/health"
        $response = Invoke-WebRequest -Uri $url -Method Head -TimeoutSec 3 -ErrorAction Stop
        if ($response.StatusCode -eq 200) {
            Write-Color "  OK Puerto $puerto - RESPONDE (Status: $($response.StatusCode))" $Green
            $servidorActivo = $true
        }
    } catch {
        Write-Color "  FALLO Puerto $puerto - No responde" $Red
    }
}

if (-not $servidorActivo) {
    Write-Color "`nADVERTENCIA: El servidor no responde en ningun puerto." $Yellow
    Write-Color "   Ejecuta: .\manage_environment.ps1 -Action docker-up" $Yellow
    exit 1
}

# ============================================================
# 2. VERIFICAR DOCKER
# ============================================================
Write-Color "`n[2] Verificando contenedores Docker..." $Cyan

try {
    $web = docker ps --filter "name=maintenance_web" --format "{{.Status}}" 2>$null
    $db = docker ps --filter "name=maintenance_db" --format "{{.Status}}" 2>$null

    if ($web -and $db) {
        Write-Color "  OK Contenedor web: $web" $Green
        Write-Color "  OK Contenedor DB : $db" $Green
    } else {
        Write-Color "  FALLO Contenedores no estan corriendo" $Red
    }
} catch {
    Write-Color "  FALLO Error verificando Docker: $_" $Red
}

# ============================================================
# 3. VERIFICAR PUERTOS EN USO POR WINDOWS
# ============================================================
Write-Color "`n[3] Verificando puertos en uso por Windows..." $Cyan

foreach ($puerto in $puertos) {
    $portInUse = Get-NetTCPConnection -LocalPort $puerto -ErrorAction SilentlyContinue
    if ($portInUse) {
        $process = Get-Process -Id $portInUse.OwningProcess -ErrorAction SilentlyContinue
        Write-Color "  Puerto $puerto en uso por: $($process.ProcessName) (PID: $($process.Id))" $Yellow
    } else {
        Write-Color "  OK Puerto $puerto libre" $Green
    }
}

# ============================================================
# 4. VERIFICAR ARCHIVO HOSTS
# ============================================================
Write-Color "`n[4] Verificando archivo hosts..." $Cyan

$hostsFile = "$env:windir\System32\drivers\etc\hosts"
if (Test-Path $hostsFile) {
    $hostsContent = Get-Content $hostsFile -ErrorAction SilentlyContinue
    $localhostEntries = $hostsContent | Select-String "127.0.0.1.*localhost"
    if ($localhostEntries) {
        Write-Color "  OK localhost esta configurado en hosts" $Green
    } else {
        Write-Color "  ADVERTENCIA: No se encontro entrada para localhost en hosts" $Yellow
    }
} else {
    Write-Color "  FALLO No se encontro archivo hosts" $Red
}

# ============================================================
# 5. PROBAR CON TELNET (si esta disponible)
# ============================================================
Write-Color "`n[5] Probando conexion TCP..." $Cyan

foreach ($puerto in 5000, 5002) {
    try {
        $tcpTest = New-Object System.Net.Sockets.TcpClient
        $result = $tcpTest.BeginConnect("127.0.0.1", $puerto, $null, $null)
        $success = $result.AsyncWaitHandle.WaitOne(3000, $false)
        if ($success) {
            Write-Color "  OK Puerto $puerto - TCP CONECTA" $Green
        } else {
            Write-Color "  FALLO Puerto $puerto - TCP NO CONECTA (timeout)" $Red
        }
        $tcpTest.Close()
    } catch {
        Write-Color "  FALLO Puerto $puerto - Error: $_" $Red
    }
}

# ============================================================
# 6. PROBAR CON CURL (si esta disponible)
# ============================================================
Write-Color "`n[6] Probando con curl..." $Cyan

try {
    $curlResult = curl -s -o nul -w "%{http_code}" http://localhost:5002/health 2>$null
    if ($curlResult -eq "200") {
        Write-Color "  OK curl: Codigo HTTP $curlResult" $Green
    } else {
        Write-Color "  FALLO curl: Codigo HTTP $curlResult" $Red
    }
} catch {
    Write-Color "  ADVERTENCIA: curl no disponible en el sistema" $Yellow
}

# ============================================================
# 7. VERIFICAR FIREWALL
# ============================================================
Write-Color "`n[7] Verificando reglas de firewall..." $Cyan

try {
    $firewallRules = Get-NetFirewallRule -DisplayName "*python*" -ErrorAction SilentlyContinue
    if ($firewallRules) {
        Write-Color "  Reglas de firewall para Python:" $Yellow
        foreach ($rule in $firewallRules) {
            Write-Color "    - $($rule.DisplayName) [$($rule.Direction)]" $Gray
        }
    } else {
        Write-Color "  No se encontraron reglas especificas de firewall para Python" $Yellow
    }
} catch {
    Write-Color "  ADVERTENCIA: No se pudo verificar firewall" $Yellow
}

# ============================================================
# 8. RECOMENDACIONES PARA CHROME
# ============================================================
Write-Color "`n[8] Recomendaciones para Chrome:" $Cyan

Write-Color "  Limpiar cache de Chrome:" $Yellow
Write-Color "     1. Abre chrome://settings/clearBrowserData" $White
Write-Color "     2. Selecciona 'Cookies y otros datos de sitios'" $White
Write-Color "     3. Selecciona 'Imagenes y archivos en cache'" $White
Write-Color "     4. Haz clic en 'Borrar datos'" $White

Write-Color "`n  Deshabilitar HSTS para localhost:" $Yellow
Write-Color "     1. Abre chrome://net-internals/#hsts" $White
Write-Color "     2. En 'Delete domain security policies', escribe 'localhost'" $White
Write-Color "     3. Haz clic en 'Delete'" $White

Write-Color "`n  Usar la URL completa:" $Yellow
Write-Color "     Escribe: http://localhost:5002/ (con el / al final)" $White

Write-Color "`n  Probar con 127.0.0.1:" $Yellow
Write-Color "     http://127.0.0.1:5002/" $White

Write-Color "`n  Abrir en modo incognito:" $Yellow
Write-Color "     Presiona Ctrl+Shift+N y prueba http://localhost:5002/" $White

Write-Color "`n  Si ninguna funciona, usa Firefox o Edge" $Yellow

# ============================================================
# 9. PRUEBA AUTOMATICA DE LOS PUERTOS
# ============================================================
Write-Color "`n[9] Probando todos los puertos disponibles..." $Cyan

foreach ($puerto in 5000, 5002, 8080) {
    try {
        $url = "http://localhost:$puerto/health"
        $response = Invoke-WebRequest -Uri $url -Method Head -TimeoutSec 2 -ErrorAction Stop
        Write-Color "  OK $url -> OK (Status: $($response.StatusCode))" $Green
    } catch {
        Write-Color "  FALLO $url -> FALLO" $Red
    }
}

Write-Color "`n======================================================" $Cyan
Write-Color "   DIAGNOSTICO COMPLETADO" $Cyan
Write-Color "======================================================" $Cyan

# Pausa para que el usuario vea el resultado
Read-Host "Presiona Enter para salir"