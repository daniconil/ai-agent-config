# Configuración personal de agentes y dotfiles

[orchestration.json](ai/orchestration.json) define los cuatro perfiles de Codex y la referencia de Pi. El [manual](ai/README.md) explica el alcance y la restauración.

```bash
./sync.sh --validate
./sync.sh --check
./sync.sh --tool codex --diff
./sync.sh --tool codex --apply
```

El comando sin opciones solo comprueba. La aplicación escribe los perfiles privados del gestor. No copia archivos desde HOME, no cambia la shell, no crea commits y no publica cambios. La copia histórica de `.zshrc` se conserva para consulta. Guarda las credenciales fuera del repositorio.

## Alcance

- En Codex, READ pide Terra 6.1 Medium, WRITE pide Sol 6.2 Medium, REFACTOR pide Astra 6.3 Medium y REVIEW pide Astra 6.3 Medium.
- Pi y T3 se auditan en modo de lectura. El modelo elegido en una conversación sigue siendo independiente.
- La [prueba aislada de Pi-subagents](ai/README.md#pi-subagents--fases-a-y-b) se ejecuta con `./sync.sh --tool pi --probe` sin habilitar el paquete globalmente.
- GitHub Actions valida la configuración sin inferencias. Copilot Student queda fuera del routing y del fallback.
- Las futuras auditorías de dependencias, cuotas y compatibilidad remota requieren evaluación separada. No envíes datos jurídicos ni privados sin autorización.

## Modelos configurados en el Autorouter

La configuración actual está definida en [`.pi/agent/autorouter.json`](.pi/agent/autorouter.json) y [`.pi/fallback-chains.json`](.pi/fallback-chains.json). Estos JSON son referencias de migración que se contrastan con piBaseline.

- Clasificador: `heuristic`.
- Modelo predeterminado: `openai/gpt-6.2-sol` con razonamiento `high`.

| Tier | Modelo | Nivel de razonamiento |
|---|---|---|
| `SIMPLE` | `fallback/simple` | `off` |
| `MEDIUM` | `openai/gpt-6.2-sol` | `low` |
| `COMPLEX` | `openai/gpt-6.2-sol` | `high` |
| `REASONING` | `openai/gpt-6.2-sol` | `max` |

### Fallback del tier SIMPLE

Orden configurado en `fallback/simple`:

1. `nvidia/nvidia/nemotron-3.5-super-vl-120b-a12b`
2. `openai/gpt-6-luna`

NVIDIA es la primera opción para tareas sencillas; si el proveedor de fallback detecta un fallo que admite reintento, OpenAI GPT-6 Luna es la siguiente opción. El objetivo es aprovechar la cuota gratuita de NVIDIA y reservar la capacidad de OpenAI para tareas de mayor complejidad. Los identificadores anteriores son los de la configuración, no una garantía de disponibilidad o gratuidad de cada modelo.

### Reglas de selección y escalado

| Tier | Palabras clave configuradas |
|---|---|
| `SIMPLE` | `usa fallback simple`, `fallback/simple`, `rápido`, `velocidad`, `simple` |
| `MEDIUM` | `razonamiento medio`, `medium` |
| `COMPLEX` | `usa sol`, `gpt-6.2-sol`, `gpt-6.2 sol`, `usa gpt-6.2 sol`, `razonamiento alto`, `usa openai sol`, `high` |
| `REASONING` | `usa sol max`, `gpt-6.2-sol max`, `gpt-6.2 sol max`, `máxima potencia`, `razonamiento máximo`, `auditoría de seguridad`, `analiza exhaustivamente`, `legal`, `jurídico`, `max` |
| `COMPLEX` | `refactorización profunda` |

- Palabra clave de escalado: `PI ESCALATE`.
- `questionReply.enabled`: `true`.

El tier `MEDIUM` usa razonamiento `low`, aunque entre sus palabras clave figure «razonamiento medio». Algunas reglas se solapan (por ejemplo, «usa sol» y «usa sol max»); en la versión 2.0.0 gana el nivel más alto entre las reglas coincidentes.
