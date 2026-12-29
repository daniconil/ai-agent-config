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
| `./sync.sh --tool pi --check` | Compara perfiles, controles, catálogo, router y paquetes |
| `./sync.sh --tool pi --apply` | Verifica, respalda y activa Pi-subagents |
| `./sync.sh --tool pi --rollback` | Deshace la última aplicación efectiva de Pi |
| `./sync.sh --tool t3 --check` | Comprueba versión y driver. La selección general distinta es informativa |

Los perfiles de Codex viven en `~/.config/config-sync/roles/`. Los respaldos y hashes viven en `~/.local/state/config-sync/`. Un respaldo manual no sustituye al punto de restauración automático. Las ediciones locales bloquean la aplicación. Revisa y reconcilia esas ediciones antes de repetir. No ejecutes dos aplicaciones simultáneas. La sustitución es atómica por archivo con reversión ante errores controlados. Una interrupción del sistema puede requerir recuperación desde el respaldo.

## Ejecutar un rol

El orquestador sigue siendo la sesión principal. [Su guía](prompts/orchestrator.md) define la decisión de delegar. El lanzador recibe un rol explícito. Desde la raíz de un proyecto autorizado puedes inspeccionar la orden sin iniciar el modelo.

```bash
python3 -B ~/Code/ai-agent-config/ai/scripts/role.py READ
```

Para enviar una tarea real a Codex, añade `--run` y pásala por entrada estándar. Esta operación consume cuota y puede transmitir contenido del proyecto. Comprueba previamente que su política lo permita.

```bash
printf '%s\n' 'Identifica los puntos de entrada del módulo público.' |
  python3 -B ~/Code/ai-agent-config/ai/scripts/role.py READ --run
```

Los perfiles se mantienen fuera del descubrimiento automático de Codex. El lanzador comprueba el catálogo, la versión y una sesión de ChatGPT. Transmite el prompt por stdin y pide el modelo, esfuerzo y sandbox por flags. Desactiva subagentes y búsqueda web. WRITE y REFACTOR exigen un worktree vinculado y limpio. READ y REVIEW piden sandbox de solo lectura.

El sandbox limita escritura. No garantiza confidencialidad de archivos legibles ni elimina la shell. Las instrucciones sobre secretos y comandos son conductuales. Usa únicamente proyectos de confianza. El lanzador no cambia de proveedor ni reintenta, aunque Codex puede aplicar recuperación interna. El plan muestra valores solicitados. No atestigua el modelo servido.

Pi requiere una instalación previa con Autorouter y pi-subagents. La selección de Codex como driver en T3 mantiene su flujo independiente.

## Pi-subagents · fases A y B

[versions.json](versions.json) fija las versiones comprobadas. La prueba inicial sigue siendo independiente de la activación global.

```bash
./sync.sh --validate
./sync.sh --tool pi --check
./sync.sh --tool pi --probe
```

La última orden es una prueba local opcional. Requiere la instalación administrada de Pi y los paquetes npm locales, Linux con namespaces, Bubblewrap y Node en /usr/bin. Utiliza el diseño de directorios del equipo actual. Si falla el aislamiento o falta una versión, la prueba se detiene. CI comprueba la política y el comparador con datos simulados sin arrancar Pi.

El laboratorio crea dos HOME desechables y arranca Pi en modo RPC sin prompt. Bubblewrap separa la red y los procesos. Solo se montan en lectura /usr, los árboles de dependencias de Pi y las sondas. El directorio temporal de cada prueba se monta con escritura. No se monta el HOME real ni se heredan sus variables. Se cargan explícitamente Autorouter, añadiendo pi-subagents únicamente al segundo arranque. Se comparan herramientas, comandos y modelos virtuales al inicio. La aparición de fallback/simple invalida la prueba.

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

## Activación global de Pi-subagents

Requiere Pi y los paquetes ya instalados según [versions.json](versions.json), el catálogo local de openai-codex y las dependencias del laboratorio Linux. Para utilizar los modelos se necesita una sesión de ChatGPT en Pi. La aplicación no instala dependencias, cambia de cuenta ni envía prompts.

1. Revisa `./sync.sh --tool pi --diff` y ejecuta `./sync.sh --tool pi --apply`.
2. Abre una sesión nueva de Pi, también si usas su driver en T3. Puedes pedir «Delega en read la explicación de src/main.py y cita las líneas relevantes». La invocación real consume cuota.
3. Comprueba el estado con `./sync.sh --tool pi --check`. Para revertir, ejecuta `./sync.sh --tool pi --rollback` y abre una sesión nueva.

El gestor registra el paquete npm con versión fija y sin skills ni plantillas del paquete. Conserva los demás paquetes y preferencias. Los perfiles y su control de rutas residen en `~/.pi/agent/agents/`. Las reglas del padre y los límites están en `~/.pi/agent/extensions/`. Las copias privadas, incluido el archivo de preferencias, permanecen en `~/.local/state/config-sync/pi/`. La restauración protege cambios posteriores en archivos gestionados y conserva preferencias ajenas. No edites la configuración simultáneamente con una aplicación.

La política del padre guía las llamadas directas a la herramienta subagent. Usa nombres en minúsculas, `options.agentScope=user` y contexto nuevo. Por ejemplo, para un cambio autorizado, la entrada de la herramienta sería

```json
{"agent":"write","task":"Actualiza la función indicada en src/main.py","worktree":true,"options":{"agentScope":"user","context":"fresh"}}
```

READ y REVIEW reciben únicamente read. WRITE y REFACTOR reciben read, edit y write. Requieren worktree vinculado para editar. El padre debe revisar los cambios y ejecutar las validaciones autorizadas. Los roles no reciben Bash ni delegación recursiva. El control de rutas rechaza salidas del directorio, enlaces y rutas sensibles conocidas. Es un filtro de herramientas, sin el aislamiento de sistema operativo del laboratorio. Usa proyectos de confianza y comprueba sus overrides. Las reglas no limitan las acciones propias del agente principal, que conserva sus propias herramientas.

La verificación de instalación recrea la configuración gestionada en un HOME temporal con los paquetes de routing y subagentes. Comprueba el registro de herramientas y abre cuatro sesiones hijas sin solicitudes a proveedores. No reproduce todas las extensiones adicionales del usuario ni desencadena delegaciones reales.

## G1–G3 · proveedores y proyectos

El gestor instala los dos JSON de piBaseline y desregistra pi-fallback-provider sin desinstalarlo. Solo adopta las copias anteriores con huellas conocidas. Un cambio local posterior bloquea la aplicación. Usa `./sync.sh --tool pi --check` y `./sync.sh --tool pi --apply`. Reinicia Pi para cargar las extensiones. Con `./sync.sh --tool pi --rollback` se recupera la versión previa, que podría reactivar las rutas anteriores.

SIMPLE usa Luna off. Los demás niveles y el modelo predeterminado usan Sol por openai-codex. Autorouter puede resolver otro nivel del mismo proveedor. Siguen vigentes los reintentos internos de Pi y los límites de la cuenta. OAuth no garantiza saldo ni impide consumir créditos.

Todos los proyectos se consideran privados. La extensión del padre comprueba OAuth y admite únicamente autorouter/tiered u openai-codex en la entrada normal y al delegar. Rechaza un archivo .pi/autorouter.json local. El marcador local `.pi/no-cloud` en el directorio de trabajo o un ancestro bloquea también el lanzador role.py. Mantén el marcador fuera de Git y repítelo en worktrees separados. Estos filtros no cubren T3, otras extensiones, comandos directos, entradas que omitan el evento input ni sesiones ya iniciadas. Para impedir toda salida se requiere aislamiento de red.

`python3 -B ai/scripts/nemotron_lab.py` crea un READ temporal con el modelo de NVIDIA, sin nivel de razonamiento forzado. Solo monta la muestra sintética, dependencias y sondas en Bubblewrap, sin red ni credenciales. Comprueba el perfil, la API declarada, la herramienta read y el montaje de solo lectura. No mide la respuesta del modelo, latencia, tokens ni precio. READ de producción conserva Terra Medium. No existe modo en línea en este laboratorio.

## G5.1 · READ por proyecto

Desde la raíz física del proyecto ejecuta este plan sin red

```bash
python3 -B ~/Code/ai-agent-config/ai/scripts/role.py READ --file README.md --task documentation
```

Elige overview, dependencies o documentation. Añadir `--run` envía el contenido completo del archivo al proveedor seleccionado y puede consumir cuota o generar costes. El runtime de Pi recibe una tarea fija y un archivo de hasta 16 KiB sin herramientas, historial ni montaje del repositorio. La ejecución conectada monta el almacén de autenticación en solo lectura. El registro local `~/.local/state/config-sync/project-read.jsonl` guarda fecha, tarea, modelo, estado y tokens. No hay reintento ni fallback entre proveedores.

- **private** es el valor predeterminado. Las lecturas usan Terra Medium por OAuth.
- **public** habilita Nemotron en las tres tareas anteriores. En `~/.config/config-sync/public-projects.json` (modo 0600, fuera de Git) guarda una lista JSON de raíces físicas, por ejemplo `["/ruta/absoluta/proyecto"]`. Retira la ruta para revocar. La antigua lista de huellas se ignora. Comprueba que el remoto sea público antes de autorizar y revoca al cambiar de remoto, reutilizar la ruta o hacer privado el proyecto.
- **sensitive** se indica con el marcador local .pi/sensitive. El lanzador solo admite lectura estructurada con Terra. El filtro del padre de Pi bloquea las entradas normales y delegaciones en este directorio.
- **no-cloud** con .pi/no-cloud bloquea el lanzador y las entradas gestionadas de Pi. Los marcadores en ancestros tienen prioridad sobre la lista pública. Mantenlos fuera de Git y repítelos en worktrees separados.

En público se exige coincidencia byte a byte con refs/remotes/origin/HEAD local. Si falta la referencia o hay cambios privados se bloquea la operación. No se consulta la visibilidad ni se actualizan referencias por red. El filtro de secretos es parcial. Las opciones anteriores --public-file y --public-task siguen exigiendo proyecto público. READ libre y el subagente nativo de Pi conservan Terra en proyectos públicos y privados. G6.5 añade la selección en la herramienta subagent para tareas estructuradas. Estas reglas no cubren T3 ni invocaciones directas externas.

## G6.1–G6.3 · READ nativo en laboratorio

Ejecuta `python3 -B ai/scripts/native_lab.py` en Linux con las versiones fijadas de Pi y pi-subagents, Bubblewrap, Git y jsonschema disponible en /usr/bin/python3. El laboratorio usa HOME y proyecto sintéticos, red aislada y una credencial ficticia. Intercepta la petición en ModelRuntime antes del transporte.

La prueba simula el evento tool_call del padre y usa el constructor y la fábrica reales de sesiones hijas de pi-subagents. Solo admite la ruta pública para tareas exactas como `READ overview sample.py`, `READ dependencies sample.py` o `READ documentation sample.py`. Las tareas libres conservan el perfil normal. Rechaza overrides, formatos estructurados inválidos y contenido sin publicar. Reutiliza la clasificación de G5.1. La sesión pública recibe una instrucción fija y una copia verificada del contenido, sin herramientas y con directorio temporal vacío. La prueba comprueba el contexto antes del transporte, no la respuesta de NVIDIA.

El adaptador del laboratorio y el permiso adicional de modelo no se instalan con sync.sh. No cargues native_parent.mjs por separado en Pi. La prueba conecta explícitamente el selector con isolatedLaunch. La ruta gestionada se describe en G6.5.

## G6.4 · despacho de READ en primer plano

`python3 -B ai/scripts/dispatch_lab.py` ejecuta la prueba local sin red. Se inyecta una llamada estructurada en el evento previo de Pi con una sesión padre de prueba y OAuth simulado. Se ejecuta la herramienta subagent instalada. La fábrica de sesiones del laboratorio reemplaza el lanzamiento heredado por uno aislado, sin herramientas ni razonamiento Medium heredado. Se comprueba que la respuesta llegue al resultado de la herramienta.

El proceso padre y el hijo permanecen sin red. El puente solo acepta el modelo previsto y un mensaje sintético exacto, una vez. Con `--live` un proceso separado usa el transporte de G5 y su instrucción fija, con acceso de lectura al almacén de autenticación de Pi. No se transmite el contexto completo de Pi. Cada ejecución en línea puede consumir cuota y requiere autorización. El tiempo incluye el arranque del transporte. La métrica de tokens procede del proveedor. La presencia de 17 es informativa para una tarea de resumen.

La prueba no activa el selector en el Pi habitual ni prueba la decisión espontánea del modelo padre. El adaptador de sesión y el puente son exclusivos del laboratorio.

## G6.5 · activación progresiva de READ

Tras `./sync.sh --tool pi --apply`, reinicia Pi. El paquete pi-subagents permanece instalado. La extensión gestionada lo registra una sola vez y envuelve la ejecución de subagent. No actives además la carga automática de las extensiones del paquete. Se requieren Linux, Bubblewrap, Git, /usr/bin/python3 con jsonschema y las versiones de Pi y pi-subagents fijadas en el repositorio.

Las solicitudes READ libres y privadas siguen el despacho habitual de Terra. El padre recibe instrucciones para formular las lecturas sencillas como `READ overview ruta`, `READ documentation ruta` o `READ dependencies ruta`. La decisión de delegar y usar ese formato corresponde al padre. Solo las llamadas estructuradas y síncronas de raíces autorizadas en G5.1 usan NVIDIA. La herramienta devuelve directamente la respuesta del transporte aislado sin abrir una sesión hija con acceso al proyecto. Ese camino no produce los artefactos de misión de un hijo convencional. El permiso de modelo del hijo normal sigue limitado a Terra.

Para desactivar inmediatamente las nuevas lecturas de Nemotron en las rutas gestionadas, ejecuta `mkdir -p ~/.config/config-sync && touch ~/.config/config-sync/disable-nemotron`. Retira el marcador para permitirlas de nuevo. El bloqueo no cancela solicitudes en curso y no deriva el trabajo a Terra. Los laboratorios explícitos con --live son independientes. No se autorizan proyectos al instalar. El registro local project-read.jsonl incluye latencyMs y tokens del transporte aislado. No incluye el consumo del padre ni el de hijos convencionales. Cada petición real depende de la facturación de la cuenta.

Para volver a la instalación anterior usa `./sync.sh --tool pi --rollback` y reinicia Pi. El respaldo es local. Antes y después de aplicar se comprueba la herramienta real en un HOME temporal sin red, con el transporte final simulado.
