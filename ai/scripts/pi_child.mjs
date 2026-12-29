// Child-only policy. Check each component, including the final file, for links.
import { lstatSync, realpathSync } from "node:fs";
import { relative, resolve, sep } from "node:path";
import { execFileSync } from "node:child_process";

export default function guard(pi) {
  pi.on("tool_call", (event, ctx) => {
    const deny = {block: true, reason: "Ruta o herramienta fuera del alcance del rol"};
    if (!["read", "write", "edit"].includes(event.toolName)) return deny;
    const path = event.input.path;
    if (!path || typeof path !== "string" || path.startsWith("~") || path.startsWith("@") ||
        path.split(sep).includes("..")) return deny;
    try {
      const root = realpathSync(ctx.cwd);
      const parts = relative(root, resolve(root, path)).split(sep);
      if (parts.some(p => !p || p === ".." || /^([.]git|[.]pi|[.]codex|[.]ssh|[.]env(?:[.].*)?|auth.json|provider-keys.json|.*[.](key|pem))$/i.test(p))) return deny;
      let target = root;
      for (const part of parts) {
        target = resolve(target, part);
        const info = lstatSync(target, {throwIfNoEntry: false});
        if (info && (info.isSymbolicLink() || (!info.isDirectory() && (!info.isFile() || info.nlink !== 1)))) return deny;
      }
      if (event.toolName !== "read") {
        const git = flag => execFileSync("git", ["rev-parse", "--path-format=absolute", flag],
          {cwd: root, encoding: "utf8", stdio: ["ignore", "pipe", "ignore"]}).trim();
        if (git("--show-toplevel") !== root || git("--git-dir") === git("--git-common-dir")) return deny;
      }
    } catch { return deny; }
  });
}
