// Laboratory entry point only. Keep the production parent and scopes untouched.
import { mkdtempSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import parent from "./pi_parent.mjs";

const selector = fileURLToPath(new URL("./native_selector.py", import.meta.url));
export default function nativeParent(pi) {
  parent({
    on(name, handler) {
      if (name === "before_agent_start") {
        pi.on(name, event => {
          const result = handler(event);
          result.systemPrompt += "\nPara READ sencillo de un archivo usa exactamente como task: READ overview ruta, READ dependencies ruta o READ documentation ruta. Nunca añadas contexto ni modelo a estas tareas.";
          return result;
        });
      } else if (name !== "tool_call") pi.on(name, handler);
      else pi.on(name, (event, ctx) => {
        const denied = handler(event, ctx);
        if (denied || event.toolName !== "subagent" || event.input.agent !== "read") return denied;
        const input = event.input;
        const match = /^READ (overview|dependencies|documentation) ([a-zA-Z0-9_][a-zA-Z0-9_.\/-]*)$/.exec(input.task);
        if (!match || match[0] !== input.task) return /^READ /.test(input.task) ? {block:true, reason:"Formato READ inválido"} : undefined;
        try {
          if (input.async || input.worktree) throw Error("isolation");
          const route = JSON.parse(execFileSync("/usr/bin/python3", ["-I", "-B", selector, match[1], match[2]], {
            cwd: ctx.cwd, env: {HOME: process.env.HOME, PATH: "/usr/bin"}, timeout: 8000,
            stdio: ["ignore", "pipe", "ignore"], encoding: "utf8"
          }));
          if (route.route === "default") return;
          if (route.route !== "public" || !route.model || !route.task) throw Error("route");
          input.model = route.model;
          input.async = false;
          input.task = route.task;
          input.options = {agentScope: "user", context: "fresh"};
        } catch {
          return {block: true, reason: "READ bloqueado sin reintentos. Comprueba política y archivo publicado."};
        }
      });
    }
  });
}

// Only called inside the disposable namespace. Its /tmp disappears on exit.
export function isolatedLaunch(build, input, agent, policy) {
  const rules = policy.nativeRead;
  if (agent.name !== "read" || input.agent !== "read" || input.model !== policy.publicRead.model ||
      input.options.context !== rules.context || rules.mode !== "offline-lab" || rules.tools.length)
    throw Error("Unexpected native READ route");
  return build({
    cwd: mkdtempSync("/tmp/read-"), host: "parent", childAgentName: agent.name,
    childIndex: 0, sessionEnabled: false, projectTrusted: false, allowNestedSubagents: false,
    maxSubagentDepth: 1, tools: rules.tools, extensions: [], model: input.model,
    systemPrompt: "Analiza únicamente el texto adjunto.", systemPromptMode: "replace",
    inheritProjectContext: false, inheritGlobalContext: false, inheritSkills: false,
  });
}
