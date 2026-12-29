import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from configuration import ROOT, load
from pi_install import PiStore


class Installation(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.base = self.home / ".pi/agent"
        self.base.mkdir(parents=True)
        self.settings = self.base / "settings.json"
        self.original = '{"packages":["npm:other"],"local":true}'
        self.settings.write_text(self.original)
        self.config = load(ROOT / "orchestration.json")

    def store(self):
        return PiStore(self.home, self.config)

    def test_roundtrip(self):
        self.store().apply()
        current = self.store()
        self.assertFalse(current.changed)
        current.apply()
        self.assertEqual(len(list(current.state.glob("backup-*"))), 1)
        self.assertEqual(len(list((self.base / "agents").glob("*.md"))), 4)
        self.assertTrue(load(self.settings)["local"])
        self.store().rollback()
        self.assertEqual(self.settings.read_text(), self.original)
        self.assertFalse(list((self.base / "agents").iterdir()))

    def test_local_settings_survive_rollback(self):
        self.store().apply()
        self.settings.write_text(json.dumps({**load(self.settings), "local": False}))
        self.store().rollback()
        self.assertEqual(load(self.settings), {"packages":["npm:other"],"local":False})

    def test_existing_role(self):
        (self.base / "agents").mkdir()
        (self.base / "agents/read.md").write_text("mine")
        with self.assertRaises(ValueError):
            self.store().apply()
        self.assertEqual(self.settings.read_text(), self.original)

    def test_router_drift_and_rollback(self):
        self.store().apply()
        chains = self.base.parent / "fallback-chains.json"
        self.assertEqual(load(chains), {})
        router = self.base / "autorouter.json"
        self.assertEqual(load(router), self.config["piBaseline"]["router"])
        chains.write_text('{"local":true}')
        with self.assertRaises(ValueError):
            self.store().apply()
        with self.assertRaises(ValueError):
            self.store().rollback()
        self.assertTrue(load(chains)["local"])

    def test_legacy_manifest(self):
        old = self.store()
        for name in ("autorouter.json", "fallback-chains.json"):
            del old.files[name], old.before[name]
        old.apply()
        self.store().apply()
        self.assertFalse(self.store().changed)
        self.store().rollback()
        self.assertFalse((self.base / "autorouter.json").exists())
        self.store().rollback()
        self.assertEqual(self.settings.read_text(), self.original)

    def test_no_external_routing(self):
        from configuration import validate
        baseline = self.config["piBaseline"]
        for key in baseline["router"]["tiers"]:
            tier = baseline["router"]["tiers"][key]
            original = tier["model"]
            tier["model"] = "fallback/simple"
            with self.assertRaises(ValueError):
                validate(self.config)
            tier["model"] = original
        self.config["projectPolicy"]["nemotronLab"]["network"] = True
        with self.assertRaises(ValueError):
            validate(self.config)

    def test_guards(self):
        subprocess.run(["node", "--input-type=module", "-e", """
import assert from "node:assert/strict";
import parent from "./pi_parent.mjs";
import child from "./pi_child.mjs";
const handlers = {};
const pi = {on: (name, fn) => handlers[name] = fn};
parent(pi);
const ctx = {cwd:process.argv[1], model:{provider:"autorouter",id:"tiered"},
  modelRegistry:{isUsingOAuth:()=>true},ui:{notify(){}}};
const call = input => handlers.tool_call({toolName:'subagent', input},ctx);
assert.equal(handlers.input({},ctx).action,"continue");
for (const override of [{model:{provider:"nvidia"}},{modelRegistry:{isUsingOAuth:()=>false}}])
  assert.equal(handlers.input({},{...ctx,...override}).action,"handled");
const request = {agent:"write", task:"change", options:{agentScope:"user"}};
assert(call(request).block);
assert(!call({...request, worktree:true}));
assert(call({...request, worktree:true, model:"fallback/simple"}).block);
const fs = await import("node:fs");
fs.writeFileSync(ctx.cwd+"/.pi/sensitive","");
assert.equal(handlers.input({},ctx).action,"handled");
assert(call({...request,worktree:true}).block);
fs.unlinkSync(ctx.cwd+"/.pi/sensitive");
fs.writeFileSync(ctx.cwd+"/.pi/no-cloud","");
assert.equal(handlers.input({},ctx).action,"handled");
assert(call({...request,worktree:true}).block);
child(pi);
const check = (toolName,path) => handlers.tool_call({toolName,input:{path}}, {cwd:process.argv[1]});
assert(!check("read","file"));
assert(check("read","../file").block);
assert(check("read",".env").block);
assert(check("write","file").block);
assert(check("bash","file").block);
""", str(self.home)], cwd=ROOT / "scripts", check=True)
