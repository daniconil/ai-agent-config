# Mantenimiento

Lee ai/README.md antes de cambiar la gestión de perfiles. Usa ai/orchestration.json como fuente de configuración. Mantén Copilot fuera de las rutas fijas. Conserva las credenciales, reglas locales, sesiones y preferencias de cada proyecto fuera de Git.

Comprueba los cambios con `./sync.sh --validate` y `python3 -B -m unittest discover -s ai/tests`. Las pruebas deben usar directorios temporales y evitar inferencias. No publiques cambios ni apliques configuraciones a HOME como parte de las pruebas.
