// Direct calls only. Do not let a tool call replace a role's model or permissions.
const writers = new Set(["write", "refactor"]);
const roles = new Set(["read", "review", ...writers]);
import { existsSync, realpathSync } from "node:fs";
import { dirname, join } from "node:path";

function permitted(ctx) {
  try {
    for (let dir = realpathSync(ctx.cwd); ; dir = dirname(dir)) {
      if (existsSync(join(dir, ".pi/sensitive")) || existsSync(join(dir, ".pi/no-cloud")) || existsSync(join(dir, ".pi/autorouter.json"))) return false;
      if (dirname(dir) === dir) break;
    }
    const model = ctx.model;
    if (model.provider !== "openai-codex" &&
        !(model.provider === "autorouter" && model.id === "tiered")) return false;
    return ctx.modelRegistry.isUsingOAuth({provider: "openai-codex"});
  } catch {
    return false;
  }
}

export default function policy(pi) {
  pi.on("input", (_, ctx) => {
    if (permitted(ctx)) return {action: "continue"};
    ctx.ui.notify("Solicitud bloqueada. Revisa el proyecto, Autorouter y OAuth de openai-codex.", "error");
    return {action: "handled"};
  });
  pi.on("before_agent_start", event => ({
    systemPrompt: event.systemPrompt + "\nSi se autoriza delegar, usa subagent con agent (read, write, refactor o review), task y options: {agentScope:'user', context:'fresh'}. Para write y refactor añade worktree:true. No sobrescribas el modelo. Para leer un archivo sencillo usa exactamente como task READ overview ruta, READ dependencies ruta o READ documentation ruta, con ruta relativa y async:false. Para diagnóstico complejo usa texto libre. Si falla la lectura no vuelvas a delegar automáticamente."
  }));
  pi.on("tool_call", (event, ctx) => {
    if (event.toolName !== "subagent") return;
    const input = event.input;
    const options = input.options ?? {};
    if (["list", "status", "result", "stop", "guide"].includes(input.action) &&
        Object.keys(input).every(k => ["action", "id"].includes(k))) return;
    if (!permitted(ctx)) return {block: true, reason: "Proyecto o proveedor bloqueado"};
    if (!roles.has(input.agent) || !input.task ||
        Object.keys(input).some(k => !["agent", "task", "worktree", "async", "options"].includes(k)) ||
        options.agentScope !== "user" || (options.context ?? "fresh") !== "fresh" ||
        Object.keys(options).some(k => !["agentScope", "context"].includes(k)) ||
        (writers.has(input.agent) && input.worktree !== true)) {
      return {block: true, reason: "Solo roles de usuario, contexto nuevo y sin overrides. WRITE y REFACTOR requieren worktree:true."};
    }
  });
}
