// Run only inside the private mount namespace. Exercise the installed resolver
// with an inert shell stub, never the Pi or Codex binary.
import { spawnSync } from "node:child_process";
import { loadConfig } from "/opt/ext/node_modules/pi-subagents/src/extension/config.js";
import { discoverAgents } from "/opt/ext/node_modules/pi-subagents/src/agents/agents.js";
import { getPiSpawnCommand } from "/opt/ext/node_modules/pi-subagents/src/runs/shared/pi-spawn.js";

const { command, args } = getPiSpawnCommand(["probe"]);
if (command !== "/lab/fake-pi" || args.length !== 1 || args[0] !== "probe") {
  throw new Error("Unexpected child command");
}
const child = spawnSync(command, args, { encoding: "utf8", timeout: 2000 });
const result = {
  simulated: child.status === 0 && child.stdout.trim() === "simulated",
  config: loadConfig(),
  count: discoverAgents(process.cwd(), "both").agents.length,
};
console.log("PI_PROBE=" + JSON.stringify(result));
