import * as pi from "/opt/pi/node_modules/@earendil-works/pi-coding-agent/dist/index.js";
import { discoverAgents } from "/opt/ext/node_modules/pi-subagents/src/agents/agents.js";
import { buildInProcessChildLaunch } from "/opt/ext/node_modules/pi-subagents/src/runs/shared/child-launch.js";
import { createDefaultChildSessionFactory } from "/opt/ext/node_modules/pi-subagents/src/runs/shared/child-session.js";

const cwd = process.cwd();
const { agents } = discoverAgents(cwd, "user");

let session;
const factory = createDefaultChildSessionFactory({loadPiCodingAgent: async () => ({
  ...pi, createAgentSession: async options => {
    const created = await pi.createAgentSession(options);
    session = created.session;
    return created;
  },
})});
import assert from "node:assert/strict";
import { readFileSync, writeFileSync, unlinkSync } from "node:fs";
import parent, { isolatedLaunch } from "./native_parent.mjs";
import { checkModelScope, resolveModelScopesForAgent } from "/opt/ext/node_modules/pi-subagents/src/runs/shared/model-scope.js";
const policy = JSON.parse(readFileSync("/lab/policy.json"));
const scope = JSON.parse(readFileSync("/lab/home/.pi/agent/settings.json")).subagents.modelScope;
const handlers = {};
parent({on: (name, fn) => handlers[name] = fn});
const ctx = {cwd, model:{provider:"autorouter",id:"tiered"}, modelRegistry:{isUsingOAuth:()=>true}};
function dispatch(task, extra={}) {
  const input = {agent:"read", task, options:{agentScope:"user"}, ...extra};
  const result = handlers.tool_call({toolName:"subagent", input}, ctx);
  return result?.block ? null : input;
}
const task = "READ overview sample.py";
try {
  assert.equal(dispatch(task, {model:policy.publicRead.model}), null);
  assert.equal(dispatch(task, {async:true}), null);
  assert.equal(dispatch(task+" PRIVATE_CANARY"), null);
  assert.equal(dispatch("Diagnostica un error complejo").model, undefined);
  assert.equal(dispatch("READ overview ../sample.py"), null);
  for (const kind of ["dependencies","documentation"])
    assert.equal(dispatch("READ "+kind+" sample.py").model, policy.publicRead.model);
  const input = dispatch(task);
  assert.equal(input?.model, policy.publicRead.model);
  assert.equal(input.options.context, "fresh");
  assert(input.task.endsWith("TOTAL = 17\n"));
  assert(!input.task.includes("sample.py"));
  writeFileSync("sample.py","PRIVATE_CANARY");
  assert.equal(dispatch(task), null);
  unlinkSync("/lab/home/"+policy.classification.publicList);
  assert.equal(dispatch(task).model, undefined);
  const a = agents.find(agent => agent.name === "read");
  const blocked = role => resolveModelScopesForAgent(scope, role, ctx.model).some(rule =>
    checkModelScope(input.model,rule,"explicit")?.severity === "error");
  assert(!blocked("read"));
  for (const role of ["write","refactor","review"]) assert(blocked(role));
  const launch = isolatedLaunch(buildInProcessChildLaunch, input, a, policy);
  const child = await factory.create(launch.session);
  assert.equal(child.modelId,input.model);
  assert.deepEqual(session.getActiveToolNames(), []);
  let captured;
  let calls = 0;
  session.modelRuntime.streamSimple = (model, context) => {
    calls++;
    captured = context;
    throw Error("offline stop");
  };
  await child.prompt(input.task);
  assert.equal(calls, 1);
  assert(captured);
  assert(!JSON.stringify(captured).includes(cwd));
  assert(!JSON.stringify(captured).includes("sample.py"));
  assert(!JSON.stringify(captured).includes("PRIVATE_CANARY"));
  assert(JSON.stringify(captured).includes("TOTAL = 17"));
  assert(!captured.tools?.length);
  assert.equal(captured.messages.filter(m => m.role === "user").length, 1);
  await child.dispose();
  console.log("PI_PROBE="+JSON.stringify({model:input.model,isolated:true}));
} finally {
  await factory.dispose();
}
