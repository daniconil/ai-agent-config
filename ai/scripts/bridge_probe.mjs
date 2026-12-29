// Disposable HOME, unshared network and a synthetic transport.
import * as pi from "/opt/pi/node_modules/@earendil-works/pi-coding-agent/dist/index.js";
import {writeFileSync,readFileSync} from "node:fs";
import assert from "node:assert/strict";
const runtime = await pi.ModelRuntime.create({refreshOnCreate:false});
runtime.isUsingOAuth = p => p === "openai-codex";
const {session} = await pi.createAgentSession({cwd:process.cwd(),modelRuntime:runtime,
  model:runtime.getModel("openai-codex","gpt-6.1-terra"),sessionManager:pi.SessionManager.inMemory()});
try {
  const tool=session.agent.state.tools.find(t=>t.name==="subagent");
  assert(tool);
  const call=async () => {
    const args={agent:"read",task:"READ overview sample.py",options:{agentScope:"user",context:"fresh"}};
    const decision=await session.agent.beforeToolCall({toolCall:{id:"probe",name:"subagent"},args});
    assert(!decision?.block);
    return tool.execute("probe",args,new AbortController().signal);
  };
  const result=await call();
  assert.equal(result.details.provider,"nvidia");
  assert.equal(result.content[0].text,"SYNTHETIC_OK");
  writeFileSync("/lab/home/.config/config-sync/disable-nemotron","");
  await assert.rejects(call, /READ bloqueado/);
  const log=readFileSync("/lab/home/.local/state/config-sync/project-read.jsonl","utf8");
  const event=JSON.parse(log);
  assert.equal(event.tokens,7);
  assert(Number.isInteger(event.latencyMs));
  assert(!log.includes("sample.py"));
  console.log('PI_PROBE={"bridge":true}');
} finally {
  await session.dispose();
  await runtime.dispose();
}
