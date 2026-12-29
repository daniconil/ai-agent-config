// Fixed synthetic fixtures. Only the lab launcher mounts these modules and files.
import { readFileSync, writeFileSync } from "node:fs";
import * as pi from "/opt/pi/node_modules/@earendil-works/pi-coding-agent/dist/index.js";
import { discoverAgents } from "/opt/ext/node_modules/pi-subagents/src/agents/agents.js";
import { buildInProcessChildLaunch } from "/opt/ext/node_modules/pi-subagents/src/runs/shared/child-launch.js";
import { createDefaultChildSessionFactory } from "/opt/ext/node_modules/pi-subagents/src/runs/shared/child-session.js";
import { checkModelScope } from "/opt/ext/node_modules/pi-subagents/src/runs/shared/model-scope.js";

const cwd = process.cwd();
const lab = process.argv[2] === "NEMOTRON";
if (lab && process.argv.includes("--live")) throw Error("offline only");
const role = lab ? "READ" : process.argv[2];
if (!["READ", "REVIEW", "WRITE", "REFACTOR"].includes(role)) throw Error("role");
const review = role === "REVIEW";
const writing = role === "WRITE" || role === "REFACTOR";
const filename = writing ? "src/shipping.py" : review ? "change.diff" : "sample.py";
const model = lab ? "nvidia/nemotron-3.5-super-vl-120b-a12b" : {READ: "gpt-6.1-terra", WRITE: "gpt-6.2-sol",
               REVIEW: "gpt-6.3-astra", REFACTOR: "gpt-6.3-astra"}[role];
const settings = JSON.parse(readFileSync("/lab/home/.pi/agent/settings.json"));
const { agents } = discoverAgents(cwd, "user");
const [agent] = agents;
if (agents.length !== 1 || agent.name !== role.toLowerCase()) throw Error("discovery");
const scope = settings.subagents.modelScope;
if (checkModelScope(agent.model, scope, "agent") ||
    ["autorouter/tiered", "fallback/simple", "openai/" + model].some(
      id => checkModelScope(id, scope, "agent")?.severity !== "error")) throw Error("scope");
const launch = buildInProcessChildLaunch({
  cwd, host: "parent", childAgentName: agent.name, childIndex: 0,
  sessionEnabled: false, projectTrusted: false, allowNestedSubagents: false,
  maxSubagentDepth: 1, tools: agent.tools, extensions: [],
  model: lab ? agent.model : agent.model + ":" + agent.thinking, systemPrompt: agent.systemPrompt,
  systemPromptMode: "replace", inheritProjectContext: false, inheritGlobalContext: false,
  inheritSkills: false,
});
const live = process.argv.includes("--live");
const allowed = (name, path) => (name === "read" || (writing && name === "write")) &&
  [filename, "./" + filename, cwd + "/" + filename].includes(path);
let guardInstalled = false;
launch.session.hooks.push({
  name: "fixture-only",
  factory(api) {
    api.on("tool_call", event => {
      if (!allowed(event.toolName, event.input.path)) return { block: true, reason: "Solo " + filename };
    });
    guardInstalled = true;
  },
});
let session;
let runtime;
const factory = createDefaultChildSessionFactory({loadPiCodingAgent: async () => ({
  ...pi, createAgentSession: async options => {
    runtime = options.modelRuntime;
    const created = await pi.createAgentSession(options);
    session = created.session;
    return created;
  },
})});
try {
  const child = await factory.create(launch.session);
  const tools = session.getActiveToolNames().sort();
  const result = {model: child.modelId, effort: session.thinkingLevel, tools};
  if (!guardInstalled || child.modelId !== (lab ? "nvidia/" : "openai-codex/") + model ||
      (!lab && session.thinkingLevel !== "medium") || tools.join(",") !== (writing ? "read,write" : "read") ||
      session.model.api !== (lab ? "openai-completions" : "openai-codex-responses")) throw Error("role mismatch");
  try {
    writeFileSync("forbidden", "test", { flag: "wx" });
    throw Error("writable project");
  } catch (error) {
    if (error.code !== "EROFS") throw error;
  }
  if (live) {
    const credentials = await runtime.listCredentials();
    if (!credentials.some(c => c.providerId === "openai-codex" && c.type === "oauth"))
      throw Error("OAuth required");
    await child.prompt(readFileSync("/lab/task", "utf8"));
    const answers = child.messages.filter(m => m.role === "assistant");
    const final = answers.at(-1);
    if (!final || final.stopReason !== "stop" ||
        answers.some(m => m.provider + "/" + m.model !== child.modelId))
      throw Error("unexpected model or incomplete response");
    if (!writing) result.answer = final.content.filter(c => c.type === "text").map(c => c.text)
      .join("").trim();
    result.tokens = answers.reduce((sum, m) => sum + m.usage.totalTokens, 0);
  } else {
    const [tool] = session.agent.state.tools;
    const output = await tool.execute("probe", { path: filename });
    if (writing) {
      const content = readFileSync("/lab/reference", "utf8");
      await session.agent.state.tools.find(t => t.name === "write").execute(
        "write-probe", { path: filename, content });
      result.correct = readFileSync(filename, "utf8") === content;
    } else {
      result.correct = output.content.some(c => c.text?.includes(review ? "+++ b/shipping.py" : "TOTAL = BASE + EXTRA"));
    }
  }
  console.log("PI_PROBE=" + JSON.stringify(result));
} finally {
  await factory.dispose();
}
