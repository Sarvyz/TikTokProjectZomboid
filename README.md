# TikTok Zomboid Controller

> *Básicamente una app para que el chat de TikTok LIVE me arruine la partida en Project Zomboid Build 42.19 en tiempo real.*

---

## ¿Qué es esto?

Es mi propia versión ligera (y gratis, sin servicios raros ni suscripciones) estilo StreamToEarn, pero hecha específicamente para **Project Zomboid Build 42.19** corriendo en un servidor dedicado local.

La idea es simple: prendo directo en TikTok, abro la app, y si alguien manda una Rosa, un Confetti, un Corgi o una Galaxia… mi personaje sufre las consecuencias **usando las APIs reales del juego** (nada de simular teclas, nada de inyectar memoria ni hacks raros que terminan en bug o baneo).

Y lo mejor: todas las reglas se pueden cambiar desde la interfaz sin tener que tocar código cada vez que quiero cambiar un regalo.

---

## ¿Cómo funciona por debajo? (sin morir en el intento)

Como Lua dentro de Project Zomboid no deja abrir sockets de red normales, tuve que armar un pequeño teléfono descompuesto pero bien ordenado:

```text
TikTok LIVE ──▶ Python (TikTokLive + motor de reglas y cola)
                      │ ▲
       API HTTP local │ │ (127.0.0.1:8765 o por LAN)
                      ▼ │
             App de escritorio en C# WPF
                      │
     Buzón de archivos .txt en Zomboid\Lua\
                      ▼
       Mod Lua en el servidor dedicado de PZ 42.19
                      │
                      ▼
            Mi personaje sufriendo 💀
```

* **`TikTokController/`** — El mod en Lua para Build 42.19. Cada efecto es un archivo suelto en `42/media/lua/shared/ZTC_Presets/`. El servidor valida todo, ejecuta lo autoritativo y le avisa al cliente.
* **`TikTokZomboid/`** — El cerebro en Python 3.11: escucha TikTok LIVE (`TikTokLive`), pasa los eventos por el motor de reglas/cooldowns/presupuestos, maneja el servidor dedicado (arranca, detecta `*** SERVER STARTED ****` y apaga limpio con `save` + `quit`) y expone una API local en HTTP+JSON.
* **`TikTokZomboidUI/`** — La interfaz gráfica en **C# WPF (.NET 10)** *(porque no quería tocar Tkinter ni con un palo)*. Tiene modo oscuro, auto-arranca el backend Python y trae 3 pestañas: **Principal**, **Configuración** (reglas, regalos y ajustes sin tocar JSON) y **Presets** (para probar cualquier efecto con un clic).

---

## Cosas que le pueden hacer a mi personaje (29 presets)

El catálogo se carga automáticamente desde el mod cuando arranca el servidor. Algunos de los que ya están probados y funcionando en 42.19:

* **Zombis y caos:** `spawn_zombie`, `spawn_runner` (corredores), `spawn_horde` (hasta 200), `kill_zombies`, `gunshot`, `car_alarm`, `house_alarm`, `shout`.
* **Inventario y equipo:** `remove_random_item`, `clear_inventory`, `remove_clothing`, `spawn_item`, `give_loadout` (arma cargada + cargadores llenos + armadura equipada al instante).
* **Sufrimiento variado:** `trip_character` (tropiezo), `scratch_random`, `drain_endurance` (te deja sin aire para no poder correr), `increase_panic`, `increase_hunger`, `increase_thirst`, `increase_fatigue` *(solo si activas dormir en `ztc.ini`)*, `kill_player` (exige `confirm=true` para no matarme por accidente con un typo).
* **Rasgos y curación:** `add_positive_trait`, `add_negative_trait` *(agarra automáticamente rasgos de mods como **More Traits**)*, `heal_character` (cura heridas y hasta la infección zombi).
* **Otros:** `message`, `random_look` *(advertencia: si lo spamean cada 10 segundos en MP, el motor 3D de PZ se marea)*, `ping`, `debug_stats`.

---

## Cómo ponerlo a andar

### Requisitos
* **Project Zomboid** y **Project Zomboid Dedicated Server** en la misma versión (**Build 42.19**).
* **Python 3.11** (`py -3.11`).
* **.NET 10 SDK** (para compilar/correr la app en C# WPF).

### 1. Instalar dependencias de Python
Desde `TikTokZomboid\`:
```powershell
py -3.11 -m pip install -r requirements.txt
```

### 2. Instalar el mod en Project Zomboid
Ejecuta:
```text
TikTokZomboid\server\install_mod.bat
```
Eso copia `TikTokController` a `%USERPROFILE%\Zomboid\mods\TikTokController`. Asegúrate de tener `Mods=TikTokController` en tu `%USERPROFILE%\Zomboid\Server\ztc.ini` (y darle admin a tu personaje con `setaccesslevel "TuUsuario" admin` en el servidor para que el anticheat no te eche al borrar ropa).

### 3. Abrir la app
Puedes abrir directo el ejecutable compilado (o compilarlo tú):
```powershell
dotnet build TikTokZomboidUI\TikTokZomboidUI.csproj -c Release
```
Y abrir `TikTokZomboidUI\bin\Release\net10.0-windows\TikTokZomboidUI.exe`.
La app arranca el backend de Python sola en segundo plano. Desde ahí le das a **Iniciar todo**, te conectas a `127.0.0.1:16261` en el juego y a sobrevivir.

### Bonus: modo 2 PCs (si tu laptop tiene 8 GB de RAM como la mía 😅)
Si correr el servidor + el juego + TikTok LIVE Studio en una sola PC te derrite la RAM:
1. En la PC con más RAM corres el servidor de PZ + el backend Python escuchando en tu red local:
   ```powershell
   py -3.11 run_api.py --host 0.0.0.0
   ```
2. En tu PC gamer juegas + transmites en TikTok LIVE Studio, te conectas al juego con la IP local del servidor (`192.168.1.X:16261`) y en la app C# pones `http://192.168.1.X:8765` arriba a la derecha.

---

## Notas honestas (para que no te agarre de sorpresa)

* **Build 42.19 es Unstable:** esto se probó y verificó a mano contra el código real de 42.19. Si PZ actualiza y cambia alguna firma interna, algún preset podría necesitar ajustes.
* **`TikTokLive` no es oficial:** depende de servicios de firma externos de la comunidad; por eso la versión está fijada en `requirements.txt` y aislada en un solo archivo (`app/tiktok_connection.py`).
* **En PowerShell**, si usas la herramienta por consola `tools\tiktok_live.py`, escribe el usuario **sin `@`** o entre comillas (`"usuario"`), porque PowerShell interpreta `@algo` como operador propio y lo manda vacío.
* **Logs:** absolutamente todo lo que pasa en el directo (regalos, likes, órdenes enviadas y lo que respondió el juego) queda guardado en `TikTokZomboid/logs/events.log`.

---

## Tests rápidos (para comprobar que no rompí nada)

Desde `TikTokZomboid\`:
```powershell
py -3.11 -m unittest discover -s tests -v
py -3.11 tools\rules_cli.py validate
py -3.11 tools\simulate_events.py --dry-run
```
