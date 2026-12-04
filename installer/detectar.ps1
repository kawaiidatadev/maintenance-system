# SAMI · detección para el instalador (v2.22). Sólo LEE datos de esta PC y de la cuenta de red de quien instala
# para proponer respuestas; no cambia nada ni envía nada fuera de la red de la empresa.
# Escribe clave=valor en el archivo indicado (UTF-8). Cada consulta tiene tiempo límite: sin dominio, queda vacía.
param([Parameter(Mandatory = $true)][string]$Salida)
$ErrorActionPreference = 'SilentlyContinue'
$lines = New-Object System.Collections.Generic.List[string]
function Add($key, $value) { if ($value) { $lines.Add("$key=" + ($value.ToString() -replace '[\r\n=]', ' ').Trim()) } }

# 1. Datos de la cuenta de red (directorio de la empresa): empresa, oficina, ciudad, correo y grupos
$job = Start-Job -ScriptBlock {
    $r = @{}
    try {
        $s = New-Object System.DirectoryServices.DirectorySearcher
        $s.Filter = "(&(objectCategory=person)(sAMAccountName=$env:USERNAME))"
        $s.ClientTimeout = [TimeSpan]::FromSeconds(5)
        foreach ($p in 'company', 'physicalDeliveryOfficeName', 'l', 'department', 'mail', 'memberOf') { [void]$s.PropertiesToLoad.Add($p) }
        $u = $s.FindOne()
        if ($u) {
            foreach ($p in 'company', 'physicalDeliveryOfficeName', 'l', 'department', 'mail') { if ($u.Properties[$p].Count) { $r[$p] = [string]$u.Properties[$p][0] } }
            $r['groups'] = @($u.Properties['memberof'] | ForEach-Object { ($_ -split ',')[0] -replace '^CN=', '' } | Sort-Object | Select-Object -First 80)
        }
    } catch { }
    try { $r['site'] = [System.DirectoryServices.ActiveDirectory.ActiveDirectorySite]::GetComputerSite().Name } catch { }
    $r
}
if (Wait-Job $job -Timeout 8) {
    $ad = Receive-Job $job
    Add 'company' $ad['company']; Add 'office' $ad['physicalDeliveryOfficeName']; Add 'city' $ad['l']
    Add 'department' $ad['department']; Add 'mail' $ad['mail']; Add 'site' $ad['site']
    foreach ($g in $ad['groups']) { Add 'group' $g }
}
Remove-Job $job -Force

# 2. Puertos libres (mismas opciones que usa SAMI al arrancar)
$busy = @(Get-NetTCPConnection -State Listen | Select-Object -ExpandProperty LocalPort)
function Free($p) { -not (($busy -contains $p) -or ($busy -contains ($p + 1)) -or ($busy -contains ($p + 2))) }
Add 'port' (@(5000, 5050, 5070, 5090, 5110, 5130) | Where-Object { Free $_ } | Select-Object -First 1)
Add 'https' (@(5443, 5453, 5463, 5473, 8443) | Where-Object { Free $_ } | Select-Object -First 1)

# 3. Unidades para respaldos: discos de esta PC distintos al del sistema y unidades de red, con espacio libre
$sys = $env:SystemDrive
Get-CimInstance Win32_LogicalDisk | Where-Object { ($_.DriveType -eq 3 -or $_.DriveType -eq 4) -and $_.DeviceID -ne $sys -and $_.FreeSpace } |
    ForEach-Object { Add 'drive' ("{0}|{1}|{2}" -f $_.DeviceID, [math]::Floor($_.FreeSpace / 1GB), $(if ($_.DriveType -eq 4) { 'red' } else { 'local' })) }

$tmp = "$Salida.tmp"
[IO.File]::WriteAllLines($tmp, $lines, (New-Object System.Text.UTF8Encoding $true))
Move-Item -Force $tmp $Salida
