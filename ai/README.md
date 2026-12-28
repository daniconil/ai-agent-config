# Operación en Linux

Usa Bash, Python 3.11 o posterior y jsonschema. En un equipo sin la dependencia, crea un entorno virtual y activa su intérprete.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r ai/requirements.txt
./sync.sh --validate
python -B -m unittest discover -s ai/tests
```

La instalación y autenticación de las herramientas se hacen fuera del gestor. Consulta [las versiones comprobadas](versions.json). La validación offline comprueba el esquema, referencias, coherencia con las dos copias históricas de Pi y compilación TOML. El filtro de posibles secretos en la configuración y los prompts es heurístico.

## Sincronización

Ejecuta desde la raíz. El selector opcional `--ai` identifica el único ámbito gestionado.

| Orden | Efecto |
|---|---|
| `./sync.sh` | Comprueba Pi, T3 y Codex. Devuelve 0 si coinciden, 2 si hay diferencias o faltan componentes y 1 si falla la validación |
| `./sync.sh --dry-run` | Plan sin escrituras |
| `./sync.sh --tool codex --diff` | Campos distintos sin imprimir contenidos locales |
| `./sync.sh --tool codex --backup` | Copia privada adicional del estado actual |
| `./sync.sh --tool codex --apply` | Valida el catálogo local, respalda e instala solo perfiles propios |
| `./sync.sh --tool codex --rollback` | Deshace la última aplicación efectiva, incluido el borrado de perfiles creados por ella |
| `./sync.sh --tool pi --check` | Compara router, cadenas, modelo de inicio y paquetes con la referencia |
| `./sync.sh --tool t3 --check` | Comprueba versión y driver. La selección general distinta es informativa |

Los archivos viven en `~/.config/config-sync/roles/`. Los respaldos y hashes viven en `~/.local/state/config-sync/`. Un respaldo manual no sustituye al punto de restauración automático. Las ediciones locales bloquean la aplicación. Revisa y reconcilia esas ediciones antes de repetir. No ejecutes dos aplicaciones simultáneas. La sustitución es atómica por archivo con reversión ante errores controlados. Una interrupción del sistema puede requerir recuperación desde el respaldo.

## Ejecutar un rol

El orquestador sigue siendo la sesión principal. [Su guía](prompts/orchestrator.md) define la decisión de delegar. El lanzador recibe un rol explícito. Desde la raíz de un proyecto autorizado puedes inspeccionar la orden sin iniciar el modelo.

```bash
python3 -B ~/Code/config-sync/ai/scripts/role.py READ
```

Para enviar una tarea real a Codex, añade `--run` y pásala por entrada estándar. Esta operación consume cuota y puede transmitir contenido del proyecto. Comprueba previamente que su política lo permita.

```bash
printf '%s\n' 'Identifica los puntos de entrada del módulo público.' |
  python3 -B ~/Code/config-sync/ai/scripts/role.py READ --run
```

Los perfiles se mantienen fuera del descubrimiento automático de Codex. El lanzador comprueba el catálogo, la versión y una sesión de ChatGPT. Transmite el prompt por stdin y pide el modelo, esfuerzo y sandbox por flags. Desactiva subagentes y búsqueda web. WRITE y REFACTOR exigen un worktree vinculado y limpio. READ y REVIEW piden sandbox de solo lectura.

El sandbox limita escritura. No garantiza confidencialidad de archivos legibles ni elimina la shell. Las instrucciones sobre secretos y comandos son conductuales. Usa únicamente proyectos de confianza. El lanzador no cambia de proveedor ni reintenta, aunque Codex puede aplicar recuperación interna. El plan muestra valores solicitados. No atestigua el modelo servido.

El flujo heredado de Pi sigue siendo independiente y puede saltar de NVIDIA a OpenAI API. No se instala en equipos nuevos mediante este gestor. La publicación global de agentes, la integración automática con T3 y la validación mediante inferencias quedan pendientes.

## Pi-subagents · fases A y B

La política `piSubagents` de [orchestration.json](orchestration.json) se usa exclusivamente en el laboratorio. [versions.json](versions.json) fija Pi 1.12.0, pi-subagents 0.87.0, Autorouter 2.0.0 y fallback 0.0.1. El chequeo considera divergencia registrar globalmente el paquete npm de pi-subagents, incluso mediante un objeto con versión. No detecta cualquier carga manual con `-e`.

```bash
./sync.sh --validate
./sync.sh --tool pi --check
./sync.sh --tool pi --probe
```

La última orden es una prueba local opcional. Requiere la instalación administrada de Pi y los paquetes npm locales, Linux con namespaces, Bubblewrap y Node en /usr/bin. Utiliza el diseño de directorios del equipo actual. Si falla el aislamiento o falta una versión, la prueba se detiene. CI comprueba la política y el comparador con datos simulados sin arrancar Pi.

El laboratorio crea dos HOME desechables y arranca Pi en modo RPC sin prompt. Bubblewrap separa la red y los procesos. Solo se montan en lectura /usr, los árboles de dependencias de Pi y las sondas. El directorio temporal de cada prueba se monta con escritura. No se monta el HOME real ni se heredan sus variables. Se cargan explícitamente Autorouter y fallback, añadiendo pi-subagents únicamente al segundo arranque. Se comparan herramientas, comandos y modelos virtuales al inicio. El registro de fallback no implica probar sus proveedores.

La comprobación auxiliar usa el descubrimiento y el resolvedor de procesos instalados. Verifica 13 agentes de control frente a cero con los incorporados deshabilitados y ejecuta un sustituto local que solo acepta la palabra de prueba. No prueba una delegación completa. No se cargan otras extensiones de usuario, skills, prompts ni perfiles de producción.

La política pide contexto nuevo, profundidad 1, cuatro lanzamientos por sesión, dos ejecuciones asíncronas activas y grupos de hasta cuatro tareas con concurrencia predeterminada 2. El contexto y la concurrencia por defecto pueden cambiar por llamada. Son valores de configuración leídos por la extensión, sin prueba de carga. No equivalen a un límite global de procesos. No se habilitan comandos de barra adicionales.

La limpieza es automática al salir o ante un fallo controlado. Para abandonar el experimento basta con dejar de invocar `--probe`. No se necesita rollback de Codex ni cambios en la instalación global.

## Fase C · READ aislado

`python3 -B ai/scripts/read_lab.py` genera temporalmente un único agente READ desde la política común. La prueba usa la fábrica de sesiones hijas de pi-subagents 0.87.0 y el SDK local de Pi. Comprueba el modelo, el razonamiento, la única herramienta activa, la lectura del archivo sintético y el rechazo de escritura por el montaje. No realiza inferencias ni prueba la selección automática por el padre. Requiere el mismo entorno local que la fase B.

La tarea pide el valor y la línea de definición de TOTAL en un archivo de tres líneas. Cada opción explícita consume cuota de una sola ruta. No se ejecutan en CI.

- `python3 -B ai/scripts/read_lab.py --live codex` usa el lanzador READ con una sesión de ChatGPT y un repositorio temporal. Codex conserva sus herramientas nativas en sandbox de solo lectura.
- `python3 -B ai/scripts/read_lab.py --live pi` requiere iniciar sesión en Pi con `pi auth login openai-codex` y elegir la cuenta de ChatGPT. El proceso de Pi recibe red y su archivo de autenticación montado en solo lectura. Se exige OAuth y el único acceso permitido por la herramienta es el archivo sintético. No hay credenciales de Codex CLI trasladadas a Pi ni fallback. Si la sesión ha caducado, renueva la autenticación fuera del laboratorio.

El tiempo incluye el arranque. Los contadores de tokens provienen de cada cliente y pueden no ser equivalentes. Una muestra comprueba funcionamiento, sin establecer una ventaja de rendimiento. No se instala ningún agente global.

## Fase D · REVIEW independiente

`python3 -B ai/scripts/read_lab.py --role REVIEW` verifica sin inferencias el perfil temporal de Astra 6.3 Medium, la lectura del diff y el bloqueo de escritura de Pi. Prueba también el sandbox Linux de Codex en un HOME temporal, por separado de la sesión del modelo. Requiere ambas instalaciones locales. La ejecución sin `--role` conserva READ.

Para repetir la medición añade **una sola** opción, `--live pi` o `--live codex`. Cada ejecución real consume cuota con los requisitos de autenticación de la fase C. No hay reintentos del lanzador ni cambio de ruta. Cada revisión comienza en un directorio diferente, con el contrato y el diff sintético, sin las conclusiones de READ o WRITE ni historial de otra revisión. La salida debe localizar una única regresión y aportar un contraejemplo con los costes esperado y observado. Se rechazan hallazgos adicionales o resultados incompletos.

En la primera ejecución las dos rutas identificaron la línea 3 de shipping.py. Para un subtotal de 5000 céntimos, el cambio de >= a > cobra 395 céntimos en vez de cero. Pi registró 7,69 segundos y 1440 tokens. Codex CLI registró 8,97 segundos y 3548 tokens. Es una prueba funcional de un solo caso. Los contadores proceden de clientes distintos. La prueba no cambia el enrutamiento predeterminado ni instala agentes globales.
