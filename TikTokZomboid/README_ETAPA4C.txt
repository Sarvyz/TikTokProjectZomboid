TikTok Zomboid Controller - Etapa 4c

Descubrimiento clave: en 42.19 multijugador el SERVIDOR manda sobre el cuerpo, las estadisticas y los
rasgos. Un cambio hecho solo en el cliente se sobrescribe. Por eso:

  * Nuevo tipo de preset: where = "both" -> se ejecuta primero en el servidor y luego en el cliente.
  * Corregidos: heal_character (v3), scratch_random (v2), add_positive_trait / add_negative_trait (v2),
    kill_zombies (usa becomeCorpseSilently).
  * Nuevos: house_alarm, give_loadout.

Si un preset da error, el detalle muestra "srv:<servidor> | cli:<cliente>" para saber en que lado fallo.

Prueba un preset suelto:
  py -3.11 tools\send_test.py run heal_character
  py -3.11 tools\send_test.py run house_alarm
  py -3.11 tools\send_test.py run give_loadout
