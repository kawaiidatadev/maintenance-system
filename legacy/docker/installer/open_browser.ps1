param(
    [string]$Url,
    [string]$PreferredBrowser = "firefox"  # firefox, chrome, edge, opera, brave, vivaldi
)

# Lista de navegadores con sus rutas de registro (orden de preferencia)
$browsers = @(
    @{ Name="Firefox"; RegPath="HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\firefox.exe" },
    @{ Name="Firefox"; RegPath="HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\firefox.exe" },
    @{ Name="Chrome";  RegPath="HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe" },
    @{ Name="Chrome";  RegPath="HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe" },
    @{ Name="Edge";    RegPath="HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe" },
    @{ Name="Edge";    RegPath="HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe" },
    @{ Name="Opera";   RegPath="HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\opera.exe" },
    @{ Name="Opera";   RegPath="HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\opera.exe" },
    @{ Name="Brave";   RegPath="HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\brave.exe" },
    @{ Name="Brave";   RegPath="HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\brave.exe" },
    @{ Name="Vivaldi"; RegPath="HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\vivaldi.exe" },
    @{ Name="Vivaldi"; RegPath="HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\vivaldi.exe" }
)

$foundPath = $null
$foundName = ""

# 1. Intentar con el navegador preferido (si se especifica)
if ($PreferredBrowser) {
    $prefLower = $PreferredBrowser.ToLower()
    foreach ($b in $browsers) {
        if ($b.Name.ToLower() -eq $prefLower) {
            if (Test-Path $b.RegPath) {
                $path = (Get-ItemProperty -Path $b.RegPath -ErrorAction SilentlyContinue)."(Default)"
                if ($path -and (Test-Path $path)) {
                    $foundPath = $path
                    $foundName = $b.Name
                    break
                }
            }
        }
    }
}

# 2. Si no se encontró el preferido, buscar cualquier navegador en orden de la lista
if (-not $foundPath) {
    foreach ($b in $browsers) {
        if (Test-Path $b.RegPath) {
            $path = (Get-ItemProperty -Path $b.RegPath -ErrorAction SilentlyContinue)."(Default)"
            if ($path -and (Test-Path $path)) {
                $foundPath = $path
                $foundName = $b.Name
                break
            }
        }
    }
}

# 3. Abrir con el navegador encontrado o con el predeterminado
if ($foundPath) {
    Write-Host "Abriendo con $foundName : $foundPath $Url"
    Start-Process -FilePath $foundPath -ArgumentList $Url
} else {
    Write-Host "Ningún navegador conocido encontrado. Usando el navegador predeterminado."
    Start-Process $Url
}