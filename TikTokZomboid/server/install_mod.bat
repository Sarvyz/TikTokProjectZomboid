@echo off
rem Copia el mod TikTokController a %USERPROFILE%\Zomboid\mods (se puede repetir tras cada cambio).
setlocal
set "SRC=%~dp0..\..\TikTokController"
set "DST=%USERPROFILE%\Zomboid\mods\TikTokController"
echo Copiando mod a: %DST%
robocopy "%SRC%" "%DST%" /MIR /NFL /NDL /NJH /NJS
if %ERRORLEVEL% GEQ 8 (
  echo ERROR al copiar el mod.
) else (
  echo Mod instalado correctamente.
)
pause
