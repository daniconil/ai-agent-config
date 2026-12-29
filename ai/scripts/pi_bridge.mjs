// Appended to the managed policy. Only the structured READ branch leaves Pi.
import { execFile } from "node:child_process";
import { homedir } from "node:os";
import { pathToFileURL } from "node:url";
import { promisify } from "node:util";

const agentDir = join(homedir(), ".pi/agent");
const helper = join(agentDir, "config-sync/scripts/native_bridge.py");
async function runBridge(ctx, task, file, signal) {
  const {stdout} = await promisify(execFile)("/usr/bin/python3", ["-I", "-B", helper, task, file], {
    cwd: ctx.cwd, env: {HOME: homedir(), PATH: "/usr/bin"}, signal, timeout: 100000,
    encoding: "utf8", maxBuffer: 131072
  });
  return stdout;
}

export function wrapRead(tool, bridge = runBridge) {
  if (tool.name !== "subagent") return tool;
  return {...tool, async execute(id, args, signal, update, ctx) {
    const original = () => tool.execute.call(tool, id, args, signal, update, ctx);
    if (args.agent !== "read" || typeof args.task !== "string" || !args.task.startsWith("READ "))
      return original();
    if (Object.keys(args).some(k => !["agent","task","async","worktree","options"].includes(k)) ||
        Object.keys(args.options ?? {}).some(k => !["agentScope","context"].includes(k)))
      throw Error("Opciones READ no permitidas");
    const match = /^READ (overview|dependencies|documentation) ([a-zA-Z0-9_][a-zA-Z0-9_./-]*)$/.exec(args.task);
    if (!match || match[0] !== args.task || args.async || args.worktree || args.model ||
        !permitted(ctx) || args.options?.agentScope !== "user" || (args.options.context ?? "fresh") !== "fresh")
      throw Error("READ estructurado bloqueado");
    let response;
    try {
      response = await bridge(ctx, match[1], match[2], signal);
    } catch {
      throw Error("READ bloqueado o interrumpido. Sin reintento ni cambio de proveedor.");
    }
    if (response === "DEFAULT\n") return original();
    if (!response.startsWith("PUBLIC\n") || !response.slice(7).trim()) throw Error("Respuesta READ inválida");
    return {content:[{type:"text", text:response.slice(7).trim()}], details:{provider:"nvidia", agent:"read"}};
  }};
}

export default async function managed(pi) {
  policy(pi);
  const pkg = join(agentDir, "npm/node_modules/pi-subagents");
  const {default: register} = await import(pathToFileURL(join(pkg,"index.js")).href);
  register(new Proxy(pi, {get(target,key) {
    if (key === "registerTool") return tool => target.registerTool(wrapRead(tool));
    return Reflect.get(target,key);
  }}));
}
