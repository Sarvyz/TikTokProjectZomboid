TikTok Zomboid Controller - Etapa 4 (reglas, configuracion y cola de eventos)

  TikTokController\   mod de Project Zomboid  (instalar con TikTokZomboid\server\install_mod.bat)
  TikTokZomboid\
      config\         settings.json, rules.json, gifts.json (editables), sample_events.jsonl
      app\            motor: reglas, cola, catalogo de presets, puente con el juego
      tools\          send_test.py, rules_cli.py, simulate_events.py
      logs\           events.log (registro de actividad)

Comandos (desde TikTokZomboid, con el servidor en marcha):
  py -3.11 tools\rules_cli.py validate            revisa rules.json y gifts.json frente a los presets del mod
  py -3.11 tools\rules_cli.py list                lista las reglas
  py -3.11 tools\simulate_events.py --dry-run     simula eventos SIN tocar el juego
  py -3.11 tools\simulate_events.py               simula eventos y APLICA los efectos en el juego

Para cambiar el comportamiento edita config\rules.json (sin programar) y ejecuta "validate".
Las reglas con errores se desactivan y se explica el motivo; no afectan a las demas.
