import * as pi from "/opt/pi/node_modules/@earendil-works/pi-coding-agent/dist/index.js";
import { discoverAgents } from "/opt/ext/node_modules/pi-subagents/src/agents/agents.js";
import { buildInProcessChildLaunch } from "/opt/ext/node_modules/pi-subagents/src/runs/shared/child-launch.js";
import { createDefaultChildSessionFactory } from "/opt/ext/node_modules/pi-subagents/src/runs/shared/child-session.js";

const cwd = process.cwd();
const { agents } = discoverAgents(cwd, "user");
const roles = [];
let session;
const factory = createDefaultChildSessionFactory({loadPiCodingAgent: async () => ({
  ...pi, createAgentSession: async options => {
    const created = await pi.createAgentSession(options);
    session = created.session;
    return created;
  },
})});
try {
  for (const a of agents) {
    const launch = buildInProcessChildLaunch({
      cwd, host: "parent", childAgentName: a.name, childIndex: 0,
      sessionEnabled: false, projectTrusted: false, allowNestedSubagents: false,
      maxSubagentDepth: 1, tools: a.tools, extensions: a.extensions,
      model: a.model + ":" + a.thinking, systemPrompt: a.systemPrompt,
      systemPromptMode: a.systemPromptMode, inheritProjectContext: false,
      inheritGlobalContext: false, inheritSkills: false,
    });
    const child = await factory.create(launch.session);
    const loaded = session.resourceLoader.getExtensions();
    const guard = loaded.extensions.some(e => e.path.endsWith("config-sync-guard.mjs"));
    roles.push([a.name, child.modelId, session.thinkingLevel,
                session.getActiveToolNames().sort(), guard && !loaded.errors.length]);
    await child.dispose();
  }
} finally {
  await factory.dispose();
}
console.log("PI_PROBE=" + JSON.stringify(roles));
