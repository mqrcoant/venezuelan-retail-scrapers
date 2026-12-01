$ErrorActionPreference = 'Stop'
$navegador = Join-Path $env:LOCALAPPDATA 'Thorium\Application\thorium.exe'
$perfil = Join-Path (Split-Path -Parent $PSScriptRoot) 'logs\plaza_thorium_profile'
if (-not (Test-Path -LiteralPath $navegador -PathType Leaf)) {
    throw "No se encontró Thorium en $navegador"
}
New-Item -ItemType Directory -Path $perfil -Force | Out-Null
$argumentos = @(
    '--remote-debugging-address=127.0.0.1',
    '--remote-debugging-port=9222',
    "--user-data-dir=`"$perfil`"",
    'https://higuerote.elplazas.com/customer/account/login/'
)
Start-Process -FilePath $navegador -ArgumentList $argumentos
Write-Output 'Thorium abierto con un perfil local para Plaza. Inicia sesión en esa ventana y déjala abierta.'
