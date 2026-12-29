# Configuración personal de agentes y dotfiles

[orchestration.json](ai/orchestration.json) define los cuatro perfiles de Codex y Pi. El [manual](ai/README.md) explica el alcance y la restauración.

```bash
./sync.sh --validate
./sync.sh --check
./sync.sh --tool codex --diff
./sync.sh --tool codex --apply
```

El comando sin opciones solo comprueba. La aplicación gestiona los perfiles seleccionados de Codex o Pi. No copia archivos desde HOME, no cambia la shell, no crea commits y no publica cambios. La copia histórica de `.zshrc` se conserva para consulta. Guarda las credenciales fuera del repositorio.

## Alcance

- En Codex, READ pide Terra 6.1 Medium, WRITE pide Sol 6.2 Medium, REFACTOR pide Astra 6.3 Medium y REVIEW pide Astra 6.3 Medium.
- Pi usa [cuatro subagentes de usuario](ai/README.md#activación-global-de-pi-subagents). T3 se audita en modo de lectura. El modelo elegido en una conversación sigue siendo independiente.
- La [prueba aislada de Pi-subagents](ai/README.md#pi-subagents--fases-a-y-b) se ejecuta con `./sync.sh --tool pi --probe` sin habilitar el paquete globalmente.
- GitHub Actions valida la configuración sin inferencias. Copilot Student queda fuera del routing y del fallback.
- Las futuras auditorías de dependencias, cuotas y compatibilidad remota requieren evaluación separada. No envíes datos jurídicos ni privados sin autorización.

## Modelos configurados en el Autorouter

La configuración actual está definida en [`.pi/agent/autorouter.json`](.pi/agent/autorouter.json) y [`.pi/fallback-chains.json`](.pi/fallback-chains.json). El gestor contrasta ambos archivos con piBaseline y los instala con respaldo.

- Clasificador: `heuristic`.
- Modelo predeterminado: `openai-codex/gpt-6.2-sol` con razonamiento `high`.

| Tier | Modelo | Nivel de razonamiento |
|---|---|---|
| `SIMPLE` | `openai-codex/gpt-6-luna` | `off` |
| `MEDIUM` | `openai-codex/gpt-6.2-sol` | `low` |
| `COMPLEX` | `openai-codex/gpt-6.2-sol` | `high` |
| `REASONING` | `openai-codex/gpt-6.2-sol` | `max` |

### Política de proveedores

Todos los niveles usan openai-codex. Se retira el salto entre proveedores y se vacían las cadenas. Nemotron queda reservado para la prueba local sin red descrita en [la guía](ai/README.md). El consumo de la cuenta sigue sujeto a su cuota y facturación.

### Reglas de selección y escalado

| Tier | Palabras clave configuradas |
|---|---|
| `SIMPLE` | `rápido`, `velocidad`, `simple` |
| `MEDIUM` | `razonamiento medio`, `medium` |
| `COMPLEX` | `usa sol`, `gpt-6.2-sol`, `gpt-6.2 sol`, `usa gpt-6.2 sol`, `razonamiento alto`, `usa openai sol`, `high` |
| `REASONING` | `usa sol max`, `gpt-6.2-sol max`, `gpt-6.2 sol max`, `máxima potencia`, `razonamiento máximo`, `auditoría de seguridad`, `analiza exhaustivamente`, `legal`, `jurídico`, `max` |
| `COMPLEX` | `refactorización profunda` |

- Palabra clave de escalado: `PI ESCALATE`.
- `questionReply.enabled`: `true`.

El tier `MEDIUM` usa razonamiento `low`, aunque entre sus palabras clave figure «razonamiento medio». Algunas reglas se solapan (por ejemplo, «usa sol» y «usa sol max»); en la versión 2.0.0 gana el nivel más alto entre las reglas coincidentes.
