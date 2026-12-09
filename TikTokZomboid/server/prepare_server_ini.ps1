# Crea Zomboid\Server\ztc.ini a partir de servertest.ini y activa el mod TikTokController.
# No modifica servertest.ini.
$dir = Join-Path $env:USERPROFILE 'Zomboid\Server'
$src = Join-Path $dir 'servertest.ini'
$dst = Join-Path $dir 'ztc.ini'
if (-not (Test-Path $src)) { Write-Host "No existe $src"; exit 1 }
if (Test-Path $dst) { Write-Host "ztc.ini ya existe; solo se actualiza la linea Mods=." } else { Copy-Item $src $dst }
$lines = Get-Content $dst
$out = foreach ($l in $lines) { if ($l -match '^Mods=') { 'Mods=TikTokController' } else { $l } }
Set-Content -Path $dst -Value $out -Encoding ASCII
Write-Host "Listo: $dst"
Select-String -Path $dst -Pattern '^(Mods|WorkshopItems|DoLuaChecksum|PublicName)=' | ForEach-Object { Write-Host ('  ' + $_.Line) }
