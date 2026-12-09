@echo off
rem ============================================================
rem  Arranque del servidor dedicado "ztc" (TikTok Zomboid Controller)
rem  Basado en tu StartServer64.bat, con heap reducido y servidor propio.
rem  No modifica el StartServer64.bat original.
rem ============================================================
setlocal
set "PZ_SERVER=C:\Program Files (x86)\Steam\steamapps\common\Project Zomboid Dedicated Server"
set "SERVER_NAME=ztc"
set "ADMIN_PASS=CambiaEstaClave123"
set "HEAP=6g"

cd /d "%PZ_SERVER%"
set PZ_CLASSPATH=java/;java/projectzomboid.jar
".\jre64\bin\java.exe" -Djava.awt.headless=true -Dzomboid.steam=1 -Dzomboid.znetlog=1 -XX:+UseZGC -XX:-CreateCoredumpOnCrash -XX:-OmitStackTraceInFastThrow -Xms%HEAP% -Xmx%HEAP% -Djava.library.path=natives/;natives/win64/;. -cp %PZ_CLASSPATH% zombie.network.GameServer -statistic 0 -servername %SERVER_NAME% -adminpassword %ADMIN_PASS%
pause
