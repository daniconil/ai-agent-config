import { writeSync } from "node:fs";
// Loaded last, only in the isolated Pi CLI. No prompt or tool invocation.
export default function probe(pi) {
  pi.on("session_start", async (_, ctx) => {
    const tools = pi.getAllTools().map(tool => tool.name);
    const commands = pi.getCommands().map(command => command.name);
    const models = ["autorouter/tiered", "fallback/simple"].filter(ref =>
      ctx.modelRegistry.find(...ref.split("/"))
    );
    const selected = ctx.model && ctx.model.provider + "/" + ctx.model.id;
    const result = { tools, commands, models, selected, active: pi.getActiveTools() };
    writeSync(1, "PI_PROBE=" + JSON.stringify(result) + "\n");
    process.exit(0);
  });
}
