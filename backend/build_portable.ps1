$ErrorActionPreference = "Stop"

$BackendDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RootDir = Split-Path -Parent $BackendDir
$PythonExe = Join-Path $BackendDir ".venv\Scripts\python.exe"
$OutRoot = Join-Path $RootDir "dist-portable"
$BundleDir = Join-Path $OutRoot "AnalizadorCedulas"

if (-not (Test-Path $PythonExe)) {
    throw "No se encontró el entorno virtual en $PythonExe"
}

Write-Host "[1/4] Verificando PyInstaller..." -ForegroundColor Cyan
$hasPyInstaller = & $PythonExe -m PyInstaller --version 2>$null
if ($LASTEXITCODE -ne 0) {
    & $PythonExe -m pip install --no-input "pyinstaller>=6.10"
}

Write-Host "[2/4] Compilando AnalizadorCedulas.exe (esto puede tardar 1-2 minutos)..." -ForegroundColor Cyan
if (Test-Path $OutRoot) {
    Remove-Item -Path $OutRoot -Recurse -Force
}
$BuildWork = Join-Path $BackendDir "build_pyinstaller"
if (Test-Path $BuildWork) {
    Remove-Item -Path $BuildWork -Recurse -Force
}

$StaticData = (Join-Path $BackendDir "app\static") + ";app/static"
Push-Location $BackendDir
try {
    & $PythonExe -m PyInstaller `
        --noconfirm `
        --clean `
        --onedir `
        --console `
        --name "AnalizadorCedulas" `
        --distpath $OutRoot `
        --workpath $BuildWork `
        --specpath $BuildWork `
        --add-data $StaticData `
        --collect-all "rapidocr" `
        --collect-all "openvino" `
        --collect-all "zxingcpp" `
        --collect-all "segno" `
        --hidden-import "uvicorn.logging" `
        --hidden-import "uvicorn.loops.auto" `
        --hidden-import "uvicorn.protocols.http.auto" `
        --hidden-import "uvicorn.protocols.websockets.auto" `
        --hidden-import "uvicorn.lifespan.on" `
        --hidden-import "multipart" `
        "run_server.py"

    if ($LASTEXITCODE -ne 0) {
        throw "Falló PyInstaller con código $LASTEXITCODE"
    }
}
finally {
    Pop-Location
}

Write-Host "[3/4] Copiando extensión compilada y scripts de inicio..." -ForegroundColor Cyan
$ExtDist = Join-Path $RootDir "extension\dist"
if (-not (Test-Path $ExtDist)) {
    throw "No se encontró $ExtDist. Ejecuta primero 'npm run build' en extension/."
}
Copy-Item -Path $ExtDist -Destination (Join-Path $BundleDir "extension") -Recurse -Force
Copy-Item -Path (Join-Path $BackendDir ".env.example") -Destination (Join-Path $BundleDir ".env.example") -Force

$AbrirCmd = @"
@echo off
cd /d "%~dp0"
echo Iniciando Analizador de Cedulas...
echo No cierres esta ventana mientras uses el sistema.
echo.
"%~dp0AnalizadorCedulas.exe"
pause
"@
Set-Content -Path (Join-Path $BundleDir "Abrir Analizador.cmd") -Value $AbrirCmd -Encoding ASCII

$FirewallCmd = @"
@echo off
cd /d "%~dp0"
echo Agregando reglas en Firewall de Windows (puerto TCP 8000 y AnalizadorCedulas.exe)...
netsh advfirewall firewall delete rule name="AnalizadorCedulas-8000" >nul 2>nul
netsh advfirewall firewall delete rule name="AnalizadorCedulas-Exe" >nul 2>nul
netsh advfirewall firewall add rule name="AnalizadorCedulas-8000" dir=in action=allow protocol=TCP localport=8000 profile=private,public
if errorlevel 1 (
  echo.
  echo [ERROR] No se pudo crear la regla. Haz clic derecho sobre este archivo y elige "Ejecutar como administrador".
  pause
  exit /b 1
)
netsh advfirewall firewall add rule name="AnalizadorCedulas-Exe" dir=in action=allow program="%~dp0AnalizadorCedulas.exe" profile=private,public enable=yes >nul 2>nul
echo.
echo [OK] Reglas creadas para redes Privadas y Publicas (puerto 8000).
echo.
echo IPs locales de este PC (verifica que coincida con la URL del QR):
ipconfig | findstr /i "IPv4"
echo.
pause
"@
Set-Content -Path (Join-Path $BundleDir "Permitir Firewall (ejecutar como Admin).cmd") -Value $FirewallCmd -Encoding ASCII

$LeemeTxt = @"
ANALIZADOR DE CEDULAS — PAQUETE PORTABLE
=======================================
No requiere instalar Python ni Node.js en este computador.

PASO 1 (Solo la primera vez - Firewall):
- Si el celular no abre el enlace QR por Wi-Fi, haz clic derecho en:
  "Permitir Firewall (ejecutar como Admin).cmd" -> Ejecutar como administrador.

PASO 2 (Abrir el servidor):
- Haz doble clic en "Abrir Analizador.cmd" (o en "AnalizadorCedulas.exe").
- Copia la "API Key" que aparece en la ventana negra.

PASO 3 (Solo la primera vez - Extension en Chrome o Edge):
- Abre chrome://extensions (o edge://extensions)
- Activa "Modo de desarrollador" (arriba a la derecha)
- Pulsa "Cargar descomprimida" y selecciona la carpeta "extension" que esta aqui adentro.
- Abre el panel lateral del Analizador de Cedulas -> pestana "Ajustes" -> pega la API Key y guarda.
"@
Set-Content -Path (Join-Path $BundleDir "LEEME.txt") -Value $LeemeTxt -Encoding UTF8

Write-Host "[4/4] Limpiando temporales de compilación..." -ForegroundColor Cyan
if (Test-Path $BuildWork) {
    Remove-Item -Path $BuildWork -Recurse -Force
}

Write-Host "`nPaquete portable listo en: $BundleDir" -ForegroundColor Green
