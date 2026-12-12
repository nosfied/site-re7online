#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import signal
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "scripts/frontend-only-activation.sh"
BASELINE_SHA = "931900e7fb7229ffd5983b5bbbf8223191108d3b09110655452a43e42f71e2d4"
SANITIZED_PM2_DUMP_FIXTURE = ROOT / "scripts/ci/fixtures/pm2-dump-6.0.14-top-level-env.sanitized.json"
PR491_CONTROL_COMMIT = "2e14baec974a8cc1397a4f3f510018bc3237c583"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_embedded_dump_comparator(live: list[dict], dump: list[dict]):
    source = SOURCE.read_text()
    match = re.search(
        r'/usr/bin/python3 - "\$live_file" "\$DUMP" "\$dump_validation" <<\'PY\'\n'
        r'(?P<body>.*?)\nPY\n',
        source,
        re.DOTALL,
    )
    if match is None:
        raise AssertionError("embedded dump comparator not found")
    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        live_path = root / "live.json"
        dump_path = root / "dump.json"
        output_path = root / "validation.json"
        comparator = root / "comparator.py"
        live_path.write_text(json.dumps(live) + "\n")
        dump_path.write_text(json.dumps(dump) + "\n")
        comparator.write_text(match.group("body") + "\n")
        result = subprocess.run(
            ["python3", "-B", str(comparator), str(live_path), str(dump_path), str(output_path)],
            text=True,
            capture_output=True,
        )
        output = json.loads(output_path.read_text()) if output_path.exists() else None
        return result, output


def pm2_row(name: str) -> dict:
    return {
        "name": name,
        "pid": 100,
        "pm2_env": {
            "pm_cwd": f"/{name}",
            "pm_exec_path": f"/{name}/index.js",
            "args": None,
            "node_args": [],
            "namespace": "default",
            "out_file": f"/logs/{name}.out",
            "error_file": f"/logs/{name}.err",
            "exec_mode": "fork_mode",
            "instances": 1,
        },
    }


class Handler(BaseHTTPRequestHandler):
    fail_path = None

    def do_GET(self):
        if self.path == self.fail_path:
            self.send_response(503); self.end_headers(); return
        if self.path.endswith("health"):
            body = b'{"ok":true,"db":"ok"}\n'
        elif self.path == "/_next/static/app.js":
            body = b"asset"
        else:
            body = b'<html><script src="/_next/static/app.js"></script></html>'
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)

    def log_message(self, *_):
        pass


class ExecutorFixture:
    def __init__(self, behavior="pass", fail_path=None, guard_open=True,
                 long_transaction_root=False, physical_preserved_components=False):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.server = socketserver.TCPServer(("127.0.0.1", 0), Handler)
        Handler.fail_path = fail_path
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True); self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.control = self.root / "control"
        (self.control / "scripts").mkdir(parents=True)
        producer = self.control / "scripts/converta-release.py"
        producer.write_text("#!/usr/bin/env python3\nprint('{\"result\":\"RELEASE VERIFIED\"}')\n")
        control = self.control / "scripts/pm2-definition-control.py"
        control.write_text("""#!/usr/bin/env python3
import argparse,json,os,pathlib,sys,time
p=argparse.ArgumentParser();p.add_argument('command')
for key in ('component','process-name','expected-cwd','expected-script','expected-interpreter','release-id','entry-sha256','build-id','pm2','stable-path','release-root','port','local-health','public-health','deadline-seconds','poll-seconds','report'): p.add_argument('--'+key,required=True)
a=p.parse_args();role='candidate' if 'candidate' in a.release_id else 'rollback';mode=os.environ.get('FAKE_READINESS','pass') if role=='candidate' else 'pass'
if mode=='delayed': time.sleep(.2);mode='pass'
if mode=='guard-drift':
 g=pathlib.Path(os.environ['FAKE_GUARD']);value=json.loads(g.read_text());value['generation']+=1;g.write_text(json.dumps(value)+'\\n');mode='pass'
if mode=='timeout': print('partial stdout',flush=True);print('partial stderr',file=sys.stderr,flush=True);time.sleep(5)
if mode=='missing': print('no report');raise SystemExit(2)
if mode=='deny': value={'result':'READINESS_DENY','component':'frontend','port':3000,'reason':'readiness_pm2_lexical_identity','sampleCount':0,'samples':[]};code=2
elif mode=='mismatch': value={'result':'READINESS_PASS','component':'api','port':3001,'releaseId':'wrong','observationMode':'existing_pm2_registration','stableSamples':3,'sampleCount':3,'samples':[]};code=0
else: value={'result':'READINESS_PASS','component':'frontend','port':3000,'releaseId':a.release_id,'observationMode':'existing_pm2_registration','stableSamples':3,'sampleCount':3,'samples':[1,2,3],'pid':123,'startTicks':456};code=0
pathlib.Path(a.report).write_text(json.dumps(value)+'\\n');print(json.dumps(value));raise SystemExit(code)
""")
        subprocess.run(["git", "init", "-q"], cwd=self.control, check=True)
        subprocess.run(["git", "config", "user.email", "fixture@example.invalid"], cwd=self.control, check=True)
        subprocess.run(["git", "config", "user.name", "Fixture"], cwd=self.control, check=True)
        subprocess.run(["git", "add", "."], cwd=self.control, check=True)
        subprocess.run(["git", "commit", "-qm", "fixture"], cwd=self.control, check=True)
        self.control_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.control, text=True).strip()

        self.release = self.root / "immutable-candidate"
        self.rollback = self.root / "immutable-rollback"
        for item, build in ((self.release, "candidate-build"), (self.rollback, "rollback-build")):
            (item / "frontend-runtime/.next").mkdir(parents=True)
            (item / "frontend-runtime/.next/BUILD_ID").write_text(build + "\n")
            entry = item / "frontend-runtime/node_modules/next/dist/bin"
            entry.mkdir(parents=True)
            (entry / "next").write_text("fixture next entry\n")
        self.physical_preserved_components = physical_preserved_components
        self.api_preserved = self.root / "immutable-api-preserved"
        self.worker_preserved = self.root / "immutable-worker-return"
        if physical_preserved_components:
            (self.api_preserved / "api-runtime/.data").mkdir(parents=True)
            (self.api_preserved / "api-runtime/index.js").write_text("preserved CB2 API\n")
            (self.api_preserved / "api-runtime/.data/tenant-state.private").write_text(
                "preserved private overlay\n")
            (self.worker_preserved / "worker-runtime").mkdir(parents=True)
            (self.worker_preserved / "worker-runtime/index.js").write_text(
                "preserved D3 worker\n")
        self.current = self.root / "current"; self.current.mkdir()
        (self.current / "frontend").symlink_to(self.rollback / "frontend-runtime")
        if physical_preserved_components:
            (self.current / "api").symlink_to(self.api_preserved / "api-runtime")
            (self.current / "worker").symlink_to(self.worker_preserved / "worker-runtime")
        self.package = self.root / "package.tar.xz"; self.package.write_bytes(b"authenticated fixture package")
        self.guard = self.root / "guard.json"; self.guard.write_text(json.dumps({"version":1,"open":guard_open,"generation":41,"tasks":{},"audit":[]})+"\n")
        self.dump = self.root / "dump.pm2"
        self.lock = self.root / "deploy.lock"
        self.counter = self.root / "restarts"; self.counter.write_text("7")
        self.save_counter = self.root / "saves"; self.save_counter.write_text("0")
        pid = os.getpid()
        def pm2_rows(restarts: int):
            def row(name, cwd, script, restart):
                return {'name': name, 'pid': pid, 'pm2_env': {'status': 'online', 'restart_time': restart,
                    'pm_cwd': cwd, 'pm_exec_path': script, 'exec_mode': 'fork_mode', 'instances': 1,
                    'args': None, 'node_args': None, 'namespace': None, 'out_file': None, 'error_file': None}}
            api_cwd = str(self.current / "api") if physical_preserved_components else '/api'
            worker_cwd = str(self.current / "worker") if physical_preserved_components else '/worker'
            return [row('re7-whatsapp-agent',api_cwd,api_cwd+'/index.js',2),
                    row('re7-whatsapp-web-worker',worker_cwd,worker_cwd+'/index.js',0),
                    row('re7-admin-front',str(self.current/'frontend'),str(self.current/'frontend/node_modules/next/dist/bin/next'),restarts)]
        self.dump.write_text(json.dumps(pm2_rows(7))+"\n"); self.dump.chmod(0o600)
        self.pm2 = self.root / "pm2"
        api_cwd = str(self.current / "api") if physical_preserved_components else "/api"
        worker_cwd = str(self.current / "worker") if physical_preserved_components else "/worker"
        self.pm2.write_text(f"""#!/usr/bin/env python3
import json,pathlib,sys
c=pathlib.Path({str(self.counter)!r})
s=pathlib.Path({str(self.save_counter)!r});dump=pathlib.Path({str(self.dump)!r})
def rows():
 r=int(c.read_text());return [
 {{'name':'re7-whatsapp-agent','pid':{pid},'pm2_env':{{'status':'online','restart_time':2,'pm_cwd':{api_cwd!r},'pm_exec_path':{(api_cwd + "/index.js")!r},'exec_mode':'fork_mode','instances':1,'args':None,'node_args':None,'namespace':None,'out_file':None,'error_file':None}}}},
 {{'name':'re7-whatsapp-web-worker','pid':{pid},'pm2_env':{{'status':'online','restart_time':0,'pm_cwd':{worker_cwd!r},'pm_exec_path':{(worker_cwd + "/index.js")!r},'exec_mode':'fork_mode','instances':1,'args':None,'node_args':None,'namespace':None,'out_file':None,'error_file':None}}}},
 {{'name':'re7-admin-front','pid':{pid},'pm2_env':{{'status':'online','restart_time':r,'pm_cwd':{str(self.current / "frontend")!r},'pm_exec_path':{str(self.current / "frontend/node_modules/next/dist/bin/next")!r},'exec_mode':'fork_mode','instances':1,'args':None,'node_args':None,'namespace':None,'out_file':None,'error_file':None}}}}]
if sys.argv[1]=='--version': print('6.0.14')
elif sys.argv[1]=='jlist': print(json.dumps(rows()))
elif sys.argv[1]=='restart': c.write_text(str(int(c.read_text())+1));print('restarted')
elif sys.argv[1]=='save': s.write_text(str(int(s.read_text())+1));dump.write_text(json.dumps(rows())+'\\n');print('saved')
else: raise SystemExit(2)
"""); self.pm2.chmod(0o700)
        self.request = self.root / "request.json"; self.request.write_text("{}\n")
        self.definition = self.root / "definition.json"; self.definition.write_text("{}\n")
        self.candidate_source = self.root / "candidate-source.json"; self.candidate_source.write_text('{"role":"candidate"}\n')
        self.rollback_source = self.root / "rollback-source.json"; self.rollback_source.write_text('{"role":"rollback"}\n')
        script = SOURCE.read_text()
        replacements = {
            "CONTROL_PLANE=3e1e46f9d9be2fe7a1562e8721e8f647d7c37ae4": f"CONTROL_PLANE={self.control_sha}",
            "TARGET=3e1e46f9d9be2fe7a1562e8721e8f647d7c37ae4": "TARGET=" + "a"*40,
            "RELEASE=immutable-3e1e46f9-external-20261212T140841Z": f"RELEASE={self.release.name}",
            "EXPECTED_PACKAGE=bcd8668f581e76b987ec88dbbbb28d818d396f390cfec13964537d8e861f60d1": f"EXPECTED_PACKAGE={digest(self.package)}",
            "EXPECTED_PRODUCER=37ef0f7d9c0f620b38d37b3ee6096b3b2dc6cf826328001067a39e283b8490de": f"EXPECTED_PRODUCER={digest(producer)}",
            "EXPECTED_CONTROL=a181618fbc59e695b692c1b37675b52ba0321e9c34400d1f78c39a3e5d1201c5": f"EXPECTED_CONTROL={digest(control)}",
            "RETURN_RELEASE=immutable-cb2cb40e-external-20261211T022825Z": f"RETURN_RELEASE={self.rollback.name}",
            "/usr/bin/timeout --signal=TERM --kill-after=5s 45s": "/usr/bin/timeout --signal=TERM --kill-after=.1s .3s",
        }
        for old, new in replacements.items():
            if old not in script: raise AssertionError(old)
            script = script.replace(old, new)
        self.generation_contract = self.root / "generation-artifacts.private.json"
        self.generation_contract.write_text(json.dumps({
            "schemaVersion": 1, "targetCommit": "a" * 40,
            "releaseId": self.release.name, "artifacts": [],
        }, sort_keys=True) + "\n")
        self.generation_contract.chmod(0o600)
        self.retirement_intent = self.root / "generation-retirement-intent.private.json"
        self.retirement_intent.write_text(json.dumps({
            "schemaVersion": 3, "state": "SEALED_FOR_EXPLICIT_AUTHORIZATION",
            "authorizationGranted": False, "targetCommit": "a" * 40,
            "releaseId": self.release.name,
            "contractSha256": digest(self.generation_contract), "commands": [],
            "executionContract": {"stopOnFirstFailure": True, "automaticRetry": False},
        }, sort_keys=True) + "\n")
        self.retirement_intent.chmod(0o600)
        self.root_policy = self.root / "root-policy.private.json"
        self.root_policy.write_text('{"schemaVersion":1,"canonicalRoots":{}}\n'); self.root_policy.chmod(0o600)
        intent_value=json.loads(self.retirement_intent.read_text());intent_value["rootPolicySha256"]=digest(self.root_policy)
        self.retirement_intent.write_text(json.dumps(intent_value,sort_keys=True)+"\n");self.retirement_intent.chmod(0o600)
        self.retirement_tool = self.root / "generation-retirement.py"
        self.retirement_counter = self.root / "retirement-count"; self.retirement_counter.write_text("0")
        self.retirement_receipt = self.root / "retirement-receipt"
        self.retirement_tool.write_text(f"""#!/usr/bin/env python3
import hashlib,json,os,pathlib,sys
c=pathlib.Path({str(self.retirement_counter)!r});c.write_text(str(int(c.read_text())+1))
args=sys.argv;root=pathlib.Path(args[args.index('--receipt-root')+1]);root.mkdir()
state='DEPLOYED_RETENTION_INCOMPLETE' if os.environ.get('FAKE_RETIREMENT')=='fail' else 'DEPLOYED_SANITIZED'
receipt=root/'execution-receipt.private.json';receipt.write_text(json.dumps({{'state':state,'intentSha256':args[args.index('--intent-sha256')+1]}})+'\\n');receipt.chmod(0o600)
print(json.dumps({{'result':state,'receiptSha256':hashlib.sha256(receipt.read_bytes()).hexdigest()}}))
raise SystemExit(2 if os.environ.get('FAKE_RETIREMENT')=='fail' else 0)
"""); self.retirement_tool.chmod(0o600)
        self.retirement_authorization = self.root / "retirement-authorization.private.json"; self.retirement_authorization.write_text('{}\n'); self.retirement_authorization.chmod(0o600)
        self.retirement_operational = self.root / "retirement-operational.private.json"
        self.retirement_operational.write_text(json.dumps({
            "activeReleases":[self.rollback.name,"immutable-api-preserved"],
            "rollbackReleases":[self.rollback.name,"immutable-api-return","immutable-worker-return"],
            "immediateRollbackReleases":{
                "api":"immutable-api-return","frontend":self.rollback.name,
                "worker":"immutable-worker-return"},
            "transitiveReturnReleases":[],
            "candidateReleases":[self.release.name],"installedVerifiedReleases":[self.release.name],"supersededCandidates":[],
            "observations":{"currentLinks":[{"path":str(self.current/"frontend"),"target":str(self.rollback/"frontend-runtime")}],
                            "pm2":{"path":str(self.pm2),"sha256":digest(self.pm2),"fingerprintSha256":"0"*64},
                            "dump":{"path":str(self.dump),"sha256":digest(self.dump)},
                            "releaseGraph":{"path":str(self.dump),"sha256":digest(self.dump)}}
        },sort_keys=True)+"\n"); self.retirement_operational.chmod(0o600)
        self.retirement_review = self.root / "retirement-review.private.json"
        if behavior == "post-select-failure":
            needle = 'atomic_select "$FINAL/frontend-runtime"\ntest "$(/usr/bin/readlink -f "$CURRENT/frontend")" = "$FINAL/frontend-runtime"'
            replacement = 'atomic_select "$FINAL/frontend-runtime"\nfalse\ntest "$(/usr/bin/readlink -f "$CURRENT/frontend")" = "$FINAL/frontend-runtime"'
            if needle not in script: raise AssertionError(needle)
            script = script.replace(needle, replacement, 1)
        if behavior == "readiness-fsync-failure":
            needle = '/usr/bin/sync -f "$stdout_file" || {'
            if needle not in script: raise AssertionError(needle)
            script = script.replace(needle, 'false || {', 1)
        if behavior == "holder-bind-failure":
            needle = "server.bind(transfer_path.name)"
            if needle not in script: raise AssertionError(needle)
            script = script.replace(
                needle,
                "raise OSError(36, 'synthetic AF_UNIX name too long')",
                1,
            )
        self.script = self.root / "executor.sh"; self.script.write_text(script); self.script.chmod(0o700)
        self.tx = self.root / "transaction"
        if long_transaction_root:
            padding = "x" * max(1, 130 - len(str(self.tx)))
            self.tx = self.root / padding / "transaction"
            if len(str(self.tx)) < 130:
                raise AssertionError("long transaction root fixture is shorter than production")
        self.env = os.environ.copy(); self.env.update({
            "RE7_TRANSACTION_ROOT":str(self.tx), "RE7_CONTROL_ROOT":str(self.control), "RE7_PACKAGE":str(self.package),
            "RE7_RELEASE_ROOT":str(self.release), "RE7_RETURN_ROOT":str(self.rollback), "RE7_DEPLOYMENT_LOCK":str(self.lock),
            "RE7_PM2":str(self.pm2), "RE7_CURRENT_ROOT":str(self.current), "RE7_CAMPAIGN_GUARD":str(self.guard), "RE7_PM2_DUMP":str(self.dump),
            "RE7_API_LOCAL_HEALTH":self.base+"/health", "RE7_API_PUBLIC_HEALTH":self.base+"/health",
            "RE7_FRONTEND_LOCAL_BASE":self.base, "RE7_FRONTEND_PUBLIC_BASE":self.base,
            "RE7_GENERATION_CONTRACT":str(self.generation_contract),
            "RE7_GENERATION_CONTRACT_SHA256":digest(self.generation_contract),
            "RE7_RETIREMENT_INTENT":str(self.retirement_intent),
            "RE7_RETIREMENT_INTENT_SHA256":digest(self.retirement_intent),
            "RE7_ROOT_POLICY":str(self.root_policy), "RE7_ROOT_POLICY_SHA256":digest(self.root_policy),
            "RE7_RETIREMENT_TOOL":str(self.retirement_tool), "RE7_RETIREMENT_TOOL_SHA256":digest(self.retirement_tool),
            "RE7_RETIREMENT_AUTHORIZATION":str(self.retirement_authorization), "RE7_RETIREMENT_AUTHORIZATION_SHA256":digest(self.retirement_authorization),
            "RE7_RETIREMENT_OPERATIONAL_STATE":str(self.retirement_operational), "RE7_RETIREMENT_OPERATIONAL_STATE_SHA256":digest(self.retirement_operational),
            "RE7_RETIREMENT_RECEIPT_ROOT":str(self.retirement_receipt), "RE7_RETIREMENT_REVIEW_OUTPUT":str(self.retirement_review),
            "FAKE_READINESS":behavior,
            "FAKE_GUARD":str(self.guard),
        })

    def run(self):
        preflight = subprocess.run(
            [str(self.script), "preflight"], env=self.env, text=True,
            capture_output=True, timeout=12)
        if preflight.returncode != 0:
            return preflight
        authority = self.tx / "preflight-authority.private.json"
        self.env["RE7_PREFLIGHT_AUTHORITY_SHA256"] = digest(authority)
        return subprocess.run(
            [str(self.script), "activate"], env=self.env, text=True,
            capture_output=True, timeout=12)

    def finalize(self, retirement="pass"):
        acceptance=self.tx/"technical-acceptance.private.json"
        acceptance.write_text(json.dumps({"accepted":True,"target":"a"*40,
                                          "release":self.release.name})+"\n")
        acceptance.chmod(0o600)
        permanent=self.tx/"acceptance.private.txt"
        permanent.write_text(json.dumps({
            "schemaVersion":2,"kind":"CONVERTA_FIXED_CURRENT_ACCEPTANCE_V2",
            "decision":"ACEITE TÉCNICO PASS","target":"a"*40,
            "release":self.release.name,"transactionRoot":str(self.tx),
            "requirements":[f"requirement-{index}" for index in range(14)],
        },sort_keys=True)+"\n");permanent.chmod(0o600)
        environment={**self.env,"FAKE_RETIREMENT":retirement,
                     "RE7_ISOLATED_TEST_CURRENT_LOCK_IDS":"1",
                     "RE7_PERMANENT_ACCEPTANCE":str(permanent),
                     "RE7_PERMANENT_ACCEPTANCE_SHA256":digest(permanent)}
        request={"schemaVersion":1,"action":"finalize","lockPath":str(self.lock),
                 "transactionRoot":str(self.tx),"executor":str(self.script),
                 "executorSha256":digest(self.script),"target":"a"*40,
                 "release":self.release.name,"acceptanceSha256":digest(acceptance),
                 "dumpPath":str(self.dump),"dumpSha256":digest(self.dump),
                 "markerPath":str(self.release/"DEPLOYED"),
                 "environment":{key:str(value) for key,value in environment.items()
                                if key.startswith("RE7_") or key=="FAKE_RETIREMENT"},
                 "terminalStates":["DEPLOYED_SANITIZED","DEPLOYED_RETENTION_INCOMPLETE"]}
        request_path=self.root/"frontend-finalization-request.private.json"
        request_path.write_text(json.dumps(request,sort_keys=True,separators=(",",":"))+"\n")
        request_path.chmod(0o600)
        return subprocess.run([sys.executable,"-B",str(ROOT/"scripts/frontend-finalization-continuation.py"),
                               "--request",str(request_path),"--request-sha256",digest(request_path)],
                              env=environment,text=True,capture_output=True,timeout=20)

    def post_terminal_retirement_request(self, authority):
        validator = self.root / "frontend-acceptance-validator.py"
        validator.write_text("""def validate_acceptance_output(path, binding, transaction_root):
 import json
 value=json.loads(path.read_text())
 if value.get('decision')!='ACEITE TÉCNICO PASS': raise ValueError('decision')
 if value.get('target')!=binding['target'] or value.get('release')!=binding['release']: raise ValueError('identity')
 if value.get('transactionRoot')!=str(transaction_root): raise ValueError('transaction')
 if len(value.get('requirements',[]))!=14: raise ValueError('requirements')
""")
        validator.chmod(0o600)
        request = {
            "schemaVersion": 3, "action": "resolve_post_terminal_retirement",
            "lockPath": str(self.lock), "transactionRoot": str(self.tx),
            "target": "a" * 40, "release": self.release.name,
            "technicalAcceptance": str(self.tx / "technical-acceptance.private.json"),
            "technicalAcceptanceSha256": digest(self.tx / "technical-acceptance.private.json"),
            "permanentAcceptance": str(self.tx / "acceptance.private.txt"),
            "permanentAcceptanceSha256": digest(self.tx / "acceptance.private.txt"),
            "permanentAcceptanceValidator": str(validator),
            "permanentAcceptanceValidatorSha256": digest(validator),
            "terminalJournal": str(self.tx / "window-state.private.json"),
            "terminalJournalSha256": digest(self.tx / "window-state.private.json"),
            "finalizeReceipt": str(self.tx / "frontend-finalization-receipt.private.json"),
            "finalizeReceiptSha256": digest(self.tx / "frontend-finalization-receipt.private.json"),
            "dumpPath": str(self.dump), "dumpSha256": digest(self.dump),
            "markerPath": str(self.release / "DEPLOYED"),
            "markerSha256": digest(self.release / "DEPLOYED"),
            "retirementTool": str(authority["tool"]),
            "retirementToolSha256": digest(authority["tool"]),
            "intent": str(authority["intent"]), "intentSha256": digest(authority["intent"]),
            "authorization": str(authority["authorization"]),
            "authorizationSha256": digest(authority["authorization"]),
            "operationalState": str(self.tx / "generation-operational.final.private.json"),
            "operationalStateSha256": digest(self.tx / "generation-operational.final.private.json"),
            "rootPolicy": str(self.root_policy), "rootPolicySha256": digest(self.root_policy),
            "receiptRoot": str(authority["receipt"]), "reviewOutput": str(authority["review"]),
            "attemptOutput": str(self.tx / "post-terminal-retirement-attempt.private.json"),
            "executionOutput": str(self.tx / "post-terminal-retirement-execution.private.json"),
            "lockReleaseAttemptOutput": str(
                self.tx / "post-terminal-retirement-lock-release-attempt.private.json"),
            "resolutionReceiptOutput": str(
                self.tx / "post-terminal-retirement-resolution-receipt.private.json"),
            "terminalStates": ["DEPLOYED_RETENTION_INCOMPLETE"],
        }
        path = self.root / "post-terminal-retirement-request.private.json"
        path.write_text(json.dumps(request, sort_keys=True, separators=(",", ":")) + "\n")
        path.chmod(0o600)
        return path, request

    def resolve_post_terminal_retirement(self, request_path):
        return subprocess.run(
            [sys.executable, "-B", str(ROOT / "scripts/frontend-finalization-continuation.py"),
             "--request", str(request_path), "--request-sha256", digest(request_path)],
            env={**self.env, "RE7_ISOLATED_TEST_CURRENT_LOCK_IDS": "1"},
            text=True, capture_output=True, timeout=30)

    def seed_real_pre_effect_retirement_denial(self, authority):
        predecessor_path, predecessor = self.post_terminal_retirement_request(authority)
        missing_parent = Path(authority["receipt"]).parent / "missing-retirement-parent"
        predecessor["receiptRoot"] = str(missing_parent / "deploy-lock-v2-receipts")
        predecessor_path.write_text(json.dumps(predecessor, sort_keys=True,
                                               separators=(",", ":")) + "\n")
        predecessor_path.chmod(0o600)
        self.lock.write_text(predecessor["intentSha256"] + "\n"); self.lock.chmod(0o600)
        info = self.lock.stat()
        lock = {"binding": predecessor["intentSha256"], "device": info.st_dev,
                "inode": info.st_ino, "uid": info.st_uid, "gid": info.st_gid,
                "mode": "0600", "nlink": 1}
        attempt = {"schemaVersion": 2, "state": "POST_TERMINAL_RETIREMENT_ATTEMPT_PREPARED",
            "automaticRetry": False, "target": predecessor["target"],
            "release": predecessor["release"],
            "terminalJournalSha256": predecessor["terminalJournalSha256"],
            "intentSha256": predecessor["intentSha256"],
            "authorizationSha256": predecessor["authorizationSha256"], "lock": lock}
        attempt_path = Path(predecessor["attemptOutput"])
        attempt_path.write_text(json.dumps(attempt, sort_keys=True, separators=(",", ":")) + "\n")
        attempt_path.chmod(0o600)
        execution = {"schemaVersion": 1,
            "state": "POST_TERMINAL_RETIREMENT_EXECUTION_STARTED", "automaticRetry": False,
            "target": predecessor["target"], "release": predecessor["release"],
            "intentSha256": predecessor["intentSha256"],
            "attemptSha256": digest(attempt_path), "lock": lock}
        execution_path = Path(predecessor["executionOutput"])
        execution_path.write_text(json.dumps(execution, sort_keys=True,
                                             separators=(",", ":")) + "\n")
        execution_path.chmod(0o600)
        probe = ("import importlib.util,json,sys;from pathlib import Path;"
            "s=importlib.util.spec_from_file_location('retirement',sys.argv[1]);"
            "m=importlib.util.module_from_spec(s);s.loader.exec_module(m);"
            "o=json.loads(Path(sys.argv[2]).read_text());"
            "\ntry:m.evidence_destination(Path(sys.argv[3]),o)"
            "\nexcept Exception as e:print('GENERATION_RETIREMENT_DENY:'+str(e),file=sys.stderr);sys.exit(2)")
        completed = subprocess.run([sys.executable, "-B", "-c", probe,
            str(authority["tool"]), str(authority["operational"]), predecessor["receiptRoot"]],
            capture_output=True, env={**self.env, "PYTHONDONTWRITEBYTECODE": "1"})
        self.assert_pre_effect = completed
        outputs = {}
        for label, raw in (("Stdout", completed.stdout), ("Stderr", completed.stderr),
                           ("Exit", f"{completed.returncode}\n".encode())):
            path = self.tx / f"post-terminal-retirement.{label.lower()}.private.txt"
            path.write_bytes(raw); path.chmod(0o600); outputs[label] = path
        return predecessor_path, predecessor, outputs

    def run_predecessor_wrapper_pre_effect_denial(self, authority):
        predecessor_path, predecessor = self.post_terminal_retirement_request(authority)
        missing_parent = Path(authority["receipt"]).parent / "missing-retirement-parent"
        predecessor["receiptRoot"] = str(missing_parent / "deploy-lock-v2-receipts")
        predecessor_path.write_text(json.dumps(predecessor, sort_keys=True,
                                               separators=(",", ":")) + "\n")
        predecessor_path.chmod(0o600)
        predecessor_wrapper = self.root / "pr491-frontend-finalization-continuation.py"
        predecessor_wrapper.write_bytes(subprocess.check_output([
            "git", "show", f"{PR491_CONTROL_COMMIT}:scripts/frontend-finalization-continuation.py"
        ], cwd=ROOT))
        predecessor_wrapper.chmod(0o600)
        expected_blob = subprocess.check_output([
            "git", "rev-parse", f"{PR491_CONTROL_COMMIT}:scripts/frontend-finalization-continuation.py"
        ], cwd=ROOT, text=True).strip()
        observed_blob = subprocess.check_output([
            "git", "hash-object", str(predecessor_wrapper)
        ], cwd=ROOT, text=True).strip()
        if observed_blob != expected_blob:
            raise AssertionError("predecessor wrapper blob mismatch")
        completed = subprocess.run([
            sys.executable, "-B", str(predecessor_wrapper), "--request", str(predecessor_path),
            "--request-sha256", digest(predecessor_path),
        ], env={**self.env, "RE7_ISOLATED_TEST_CURRENT_LOCK_IDS": "1"},
            text=True, capture_output=True, timeout=30)
        outputs = {
            "Stdout": self.tx / "post-terminal-retirement.stdout.private.txt",
            "Stderr": self.tx / "post-terminal-retirement.stderr.private.txt",
            "Exit": self.tx / "post-terminal-retirement.exit.private.txt",
        }
        return predecessor_path, predecessor, outputs, predecessor_wrapper, expected_blob, completed

    def pre_effect_successor_request(self, authority, predecessor_path, predecessor, outputs):
        successor_authorization = Path(authority["authorization"]).with_name(
            "retirement-successor-authorization.private.json")
        value = json.loads(Path(authority["authorization"]).read_text())
        value["authorizationId"] = "frontend-pre-effect-successor-zero-action"
        successor_authorization.write_text(json.dumps(value, sort_keys=True,
            separators=(",", ":")) + "\n"); successor_authorization.chmod(0o600)
        parent_authorization = self.tx / "parent-materialization-authorization.private.json"
        parent_value = {"schemaVersion": 1,
            "kind": "POST_TERMINAL_RETIREMENT_EVIDENCE_PARENT_MATERIALIZATION_AUTHORIZE_ONCE_V1",
            "decision": "AUTHORIZE_ONCE", "automaticRetry": False,
            "authorizationId": "fixture-parent-materialization", "owner": "fixture-owner",
            "predecessorRequestSha256": digest(predecessor_path),
            "predecessorExecutionSha256": digest(Path(predecessor["executionOutput"])),
            "failurePredicate": "evidence_destination_parent_missing:deploy-lock-v2-receipts",
            "parentPath": str(Path(predecessor["receiptRoot"]).parent),
            "receiptRoot": predecessor["receiptRoot"],
            "successorAuthorizationSha256": digest(successor_authorization)}
        parent_authorization.write_text(json.dumps(parent_value, sort_keys=True,
            separators=(",", ":")) + "\n"); parent_authorization.chmod(0o600)
        request = dict(predecessor)
        request.update({"schemaVersion": 4,
            "action": "resolve_pre_effect_post_terminal_retirement",
            "authorization": str(successor_authorization),
            "authorizationSha256": digest(successor_authorization),
            "attemptOutput": str(self.tx / "post-terminal-retirement-successor-attempt.private.json"),
            "executionOutput": str(self.tx / "post-terminal-retirement-successor-execution.private.json"),
            "lockReleaseAttemptOutput": str(self.tx / "post-terminal-retirement-successor-lock-release-attempt.private.json"),
            "resolutionReceiptOutput": str(self.tx / "post-terminal-retirement-successor-resolution-receipt.private.json"),
            "predecessorRequest": str(predecessor_path),
            "predecessorRequestSha256": digest(predecessor_path),
            "predecessorStdout": str(outputs["Stdout"]), "predecessorStdoutSha256": digest(outputs["Stdout"]),
            "predecessorStderr": str(outputs["Stderr"]), "predecessorStderrSha256": digest(outputs["Stderr"]),
            "predecessorExit": str(outputs["Exit"]), "predecessorExitSha256": digest(outputs["Exit"]),
            "preEffectResolutionOutput": str(self.tx / "post-terminal-retirement-pre-effect-resolution.private.json"),
            "parentMaterializationAuthorization": str(parent_authorization),
            "parentMaterializationAuthorizationSha256": digest(parent_authorization),
            "parentMaterializationAttemptOutput": str(self.tx / "post-terminal-retirement-parent-materialization-attempt.private.json"),
            "parentMaterializationReceiptOutput": str(self.tx / "post-terminal-retirement-parent-materialization-receipt.private.json")})
        path = self.root / "post-terminal-retirement-successor-request.private.json"
        path.write_text(json.dumps(request, sort_keys=True, separators=(",", ":")) + "\n")
        path.chmod(0o600)
        return path, request

    def close_rolled_back_lock(self):
        state = self.tx / "window-state.private.json"
        environment = {**self.env, "RE7_ROLLED_BACK_STATE_SHA256": digest(state)}
        before = state.read_bytes()
        result = subprocess.run(
            [str(self.script), "close-rolled-back-lock"], env=environment,
            text=True, capture_output=True, timeout=12,
        )
        if state.read_bytes() != before:
            raise AssertionError("terminal rollback state was rewritten")
        return result

    def use_real_zero_action_retirement(self):
        """Bind finalize to the canonical retirement consumer with no commands."""
        canonical = self.root / "canonical"
        repository = canonical / "repository"
        worktrees = canonical / "worktrees"
        outputs = canonical / "outputs"
        releases = canonical / "releases"
        staging = canonical / "staging"
        evidence = canonical / "evidence"
        for path in (repository, worktrees, outputs, releases, staging, evidence):
            path.mkdir(parents=True, mode=0o700)
        canonical.chmod(0o700)
        (repository / "tracked").write_text("fixture\n")
        subprocess.run(["git", "init", "-q"], cwd=repository, check=True)
        subprocess.run(["git", "config", "user.email", "fixture@example.invalid"], cwd=repository, check=True)
        subprocess.run(["git", "config", "user.name", "Fixture"], cwd=repository, check=True)
        subprocess.run(["git", "add", "."], cwd=repository, check=True)
        subprocess.run(["git", "commit", "-qm", "fixture"], cwd=repository, check=True)

        old_release, old_rollback = self.release, self.rollback
        self.release = releases / old_release.name
        self.rollback = releases / old_rollback.name
        shutil.move(old_release, self.release)
        shutil.move(old_rollback, self.rollback)
        (self.current / "frontend").unlink()
        (self.current / "frontend").symlink_to(self.rollback / "frontend-runtime")
        if self.physical_preserved_components:
            old_api, old_worker = self.api_preserved, self.worker_preserved
            self.api_preserved = releases / old_api.name
            self.worker_preserved = releases / old_worker.name
            shutil.move(old_api, self.api_preserved)
            shutil.move(old_worker, self.worker_preserved)
            (self.current / "api").unlink()
            (self.current / "worker").unlink()
            (self.current / "api").symlink_to(self.api_preserved / "api-runtime")
            (self.current / "worker").symlink_to(self.worker_preserved / "worker-runtime")
        self.env.update({"RE7_RELEASE_ROOT": str(self.release),
                         "RE7_RETURN_ROOT": str(self.rollback)})

        generation = outputs / "generation"
        generation.mkdir(mode=0o700)
        manifest = generation / "manifest.json"; manifest.write_text("{}\n")
        index = generation / "index.sha256"; index.write_text("fixture\n")
        lifecycle = generation / "generation-lifecycle.private.json"
        lifecycle.write_text(json.dumps({"schemaVersion": 1,
            "generationId": self.release.name, "targetCommit": "a" * 40,
            "state": "COMPLETE"}, sort_keys=True, separators=(",", ":")) + "\n")
        lifecycle.chmod(0o600)
        writer_lock = outputs / ".generation-build.lock"
        writer_lock.write_bytes(b""); writer_lock.chmod(0o600)

        def policy_entry(path):
            info = path.lstat()
            return {"path": str(path), "ownerUid": info.st_uid,
                    "groupGid": info.st_gid,
                    "allowedModes": [f"0{info.st_mode & 0o777:03o}"]}

        policy = evidence / "root-policy.private.json"
        policy.write_text(json.dumps({"schemaVersion": 1, "canonicalRoots": {
            "repository": policy_entry(repository),
            "worktrees": policy_entry(worktrees), "outputs": policy_entry(outputs),
            "releases": policy_entry(releases), "staging": policy_entry(staging),
            "evidence": [{**policy_entry(evidence), "allowedModes": ["0700"]}],
        }}, sort_keys=True, separators=(",", ":")) + "\n"); policy.chmod(0o600)

        def metrics(path):
            items = [path]
            if path.is_dir():
                items.extend(path.rglob("*"))
            seen = set(); size = blocks = inodes = 0
            structure = hashlib.sha256()
            for item in sorted(items,
                    key=lambda candidate: os.fsencode(str(candidate.relative_to(path.parent)))):
                info = item.lstat(); identity = (info.st_dev, info.st_ino)
                relative = "." if item == path else item.relative_to(path).as_posix()
                kind = ("symlink" if item.is_symlink() else "directory" if item.is_dir()
                        else "regular" if item.is_file() else "other")
                link = os.readlink(item) if kind == "symlink" else None
                encoded = json.dumps({"path": relative, "type": kind,
                    "mode": info.st_mode & 0o777, "size": info.st_size,
                    "mtimeNs": info.st_mtime_ns, "link": link},
                    sort_keys=True, separators=(",", ":")) + "\n"
                structure.update(encoded.encode())
                if identity in seen:
                    continue
                seen.add(identity); size += info.st_size
                blocks += info.st_blocks * 512; inodes += 1
            return {"sizeBytes": size, "allocatedBytes": blocks, "inodes": inodes,
                    "structuralSha256": structure.hexdigest()}

        def artifact(path, kind, state):
            info = path.lstat()
            measured = metrics(path)
            digest_value = ({"structural": "fixture"} if path.is_dir() else
                            {"sha256": digest(path)})
            return {"path": str(path), "releaseId": self.release.name,
                "targetCommit": "a" * 40,
                "expectedType": "directory" if path.is_dir() else "regular_file",
                "initialIdentity": {"device": info.st_dev, "inode": info.st_ino},
                "observedIdentity": {"device": info.st_dev, "inode": info.st_ino},
                **measured, "digest": digest_value, "class": kind, "state": state,
                "retirableOn": "fixture", "dependencies": []}

        contract = generation / "generation-artifacts.private.json"
        contract_value = {"schemaVersion": 1, "generationId": self.release.name,
            "releaseId": self.release.name, "targetCommit": "a" * 40,
            "state": "COMPLETE", "writerLockPath": str(writer_lock),
            "classes": sorted(["DERIVED_OUTPUT_RUNTIME", "DERIVED_STAGING", "DERIVED_WORKTREE",
                "EVIDENCE_PRESERVE", "PACKAGE_PRESERVE", "PRIVATE_DATA_NEVER_RETIRE",
                "RELEASE_RUNTIME"]), "privateDataPolicy": "PRIVATE_DATA_NEVER_RETIRE",
            "privateDataOverlay": {"path": "api-runtime/.data",
                "classification": "PRIVATE_DATA_NEVER_RETIRE",
                "state": "ACTIVE_DEPENDENCY", "retirableOn": "NEVER_AUTOMATIC"},
            "artifacts": [
                artifact(self.package, "PACKAGE_PRESERVE", "ACTIVE_DEPENDENCY"),
                artifact(manifest, "PACKAGE_PRESERVE", "ACTIVE_DEPENDENCY"),
                artifact(index, "PACKAGE_PRESERVE", "ACTIVE_DEPENDENCY"),
                artifact(lifecycle, "EVIDENCE_PRESERVE", "ACTIVE_DEPENDENCY"),
            ]}
        contract.write_text(json.dumps(contract_value, sort_keys=True, separators=(",", ":")) + "\n")
        contract.chmod(0o600)

        rows = json.loads(subprocess.check_output([str(self.pm2), "jlist"], text=True))
        keys = ("name", "pid", "status", "restart_time", "pm_cwd", "pm_exec_path",
                "exec_mode", "instances", "args", "node_args", "namespace",
                "out_file", "error_file")
        projected = []
        for row in rows:
            env = row.get("pm2_env", {})
            projected.append({key: row.get(key, env.get(key)) for key in keys})
        fingerprint = hashlib.sha256((json.dumps(sorted(projected,
            key=lambda item: str(item.get("name"))), sort_keys=True,
            separators=(",", ":")) + "\n").encode()).hexdigest()
        active = [self.rollback.name, "immutable-api-preserved"]
        if self.physical_preserved_components:
            active.append(self.worker_preserved.name)
        rollback = [self.rollback.name, "immutable-api-return", "immutable-worker-return"]
        immediate = {"api": "immutable-api-return",
            "frontend": self.rollback.name, "worker": "immutable-worker-return"}
        if self.physical_preserved_components:
            rollback = [self.rollback.name, self.api_preserved.name,
                        self.worker_preserved.name]
            immediate = {"api": self.api_preserved.name,
                "frontend": self.rollback.name, "worker": self.worker_preserved.name}
        graph = evidence / "release-graph.private.json"
        graph_value = {"activeReleases": active, "rollbackReleases": rollback,
            "transitiveReturnReleases": [], "candidateReleases": [self.release.name],
            "installedVerifiedReleases": [self.release.name], "supersededCandidates": [],
            "immediateRollbackReleases": immediate}
        graph.write_text(json.dumps(graph_value, sort_keys=True, separators=(",", ":")) + "\n")
        graph.chmod(0o600)
        operational = evidence / "operational.private.json"
        current_paths = [str(self.rollback / "frontend-runtime")]
        current_links = [{"path": str(self.current / "frontend"),
                          "target": str(self.rollback / "frontend-runtime")}]
        if self.physical_preserved_components:
            current_paths.extend([str(self.api_preserved / "api-runtime"),
                                  str(self.worker_preserved / "worker-runtime")])
            current_links.extend([
                {"path": str(self.current / "api"),
                 "target": str(self.api_preserved / "api-runtime")},
                {"path": str(self.current / "worker"),
                 "target": str(self.worker_preserved / "worker-runtime")},
            ])
        operational_value = {"schemaVersion": 2, "generationId": self.release.name,
            "releaseId": self.release.name, "targetCommit": "a" * 40,
            "gitRepository": str(repository),
            "currentPaths": current_paths,
            "pm2LivePaths": [], "pm2DumpPaths": [], "dependencies": [],
            **graph_value,
            "controlPlaneArtifacts": [{"path": str(self.script),
                                         "sha256": digest(self.script), "copied": True}],
            "deploymentState": {"state": "PENDING"},
            "canonicalRoots": {"repository": str(repository), "worktrees": str(worktrees),
                "outputs": str(outputs), "releases": str(releases), "staging": str(staging),
                "evidence": [str(evidence)]},
            "observations": {"currentLinks": current_links,
                "pm2": {"path": str(self.pm2), "sha256": digest(self.pm2),
                         "fingerprintSha256": fingerprint},
                "dump": {"path": str(self.dump), "sha256": digest(self.dump)},
                "releaseGraph": {"path": str(graph), "sha256": digest(graph)}}}
        operational.write_text(json.dumps(operational_value, sort_keys=True,
                                           separators=(",", ":")) + "\n")
        operational.chmod(0o600)
        intent = evidence / "retirement-intent.private.json"
        commands = evidence / "retirement-commands.private.txt"
        review = generation / "generation-review.private.json"
        tool_root = evidence / "retirement-tool"
        tool_root.mkdir(mode=0o700)
        for name in ("generation-retirement.py", "preparation_artifact_lifecycle.py",
                     "operational_state_contract.py"):
            destination = tool_root / name
            shutil.copyfile(ROOT / "scripts" / name, destination)
            destination.chmod(0o600)
        tool = tool_root / "generation-retirement.py"
        prepared = subprocess.run([sys.executable, "-B", str(tool), "prepare",
            "--contract", str(contract), "--contract-sha256", digest(contract),
            "--lifecycle", str(lifecycle), "--lifecycle-sha256", digest(lifecycle),
            "--operational-state", str(operational), "--operational-state-sha256", digest(operational),
            "--root-policy", str(policy), "--root-policy-sha256", digest(policy),
            "--deployment-lock", str(self.lock), "--intent-output", str(intent),
            "--commands-output", str(commands), "--review-output", str(review),
            "--reviewer", "fixture-owner", "--reason", "frontend composed zero action"],
            text=True, capture_output=True, check=False)
        if prepared.returncode != 0:
            raise AssertionError((prepared.stdout, prepared.stderr))
        if json.loads(intent.read_text())["commands"] != []:
            raise AssertionError("retirement intent is not zero-action")
        authorization = evidence / "retirement-authorization.private.json"
        authorization.write_text(json.dumps({"schemaVersion": 1,
            "authorizationId": "frontend-composed-zero-action", "decision": "AUTHORIZE_ONCE",
            "intentSha256": digest(intent), "approvedPaths": [], "owner": "fixture-owner"},
            sort_keys=True, separators=(",", ":")) + "\n"); authorization.chmod(0o600)
        receipt = evidence / "retirement-receipt"
        self.retirement_tool = tool
        self.retirement_intent = intent; self.retirement_authorization = authorization
        self.retirement_operational = operational; self.generation_contract = contract
        self.root_policy = policy; self.retirement_receipt = receipt
        self.retirement_review = review
        self.env.update({
            "RE7_GENERATION_CONTRACT": str(contract),
            "RE7_GENERATION_CONTRACT_SHA256": digest(contract),
            "RE7_RETIREMENT_INTENT": str(intent), "RE7_RETIREMENT_INTENT_SHA256": digest(intent),
            "RE7_ROOT_POLICY": str(policy), "RE7_ROOT_POLICY_SHA256": digest(policy),
            "RE7_RETIREMENT_TOOL": str(tool), "RE7_RETIREMENT_TOOL_SHA256": digest(tool),
            "RE7_RETIREMENT_AUTHORIZATION": str(authorization),
            "RE7_RETIREMENT_AUTHORIZATION_SHA256": digest(authorization),
            "RE7_RETIREMENT_OPERATIONAL_STATE": str(operational),
            "RE7_RETIREMENT_OPERATIONAL_STATE_SHA256": digest(operational),
            "RE7_RETIREMENT_RECEIPT_ROOT": str(receipt),
            "RE7_RETIREMENT_REVIEW_OUTPUT": str(review),
        })
        return {"contract": contract, "intent": intent, "authorization": authorization,
                "operational": operational, "review": review, "receipt": receipt,
                "tool": tool, "commands": commands}

    def release_holder(self):
        holder_file = self.tx / "lock-holder.private.json"
        if not holder_file.exists(): return
        holder = json.loads(holder_file.read_text())
        try: os.kill(holder["pid"], signal.SIGTERM)
        except ProcessLookupError: pass
        for _ in range(100):
            try: os.kill(holder["pid"], 0)
            except ProcessLookupError: break
            time.sleep(.01)
        for key in ("controlPath","transferPath"):
            path=Path(holder.get(key,""))
            if path.exists() or path.is_symlink(): path.unlink()

    def close(self):
        self.release_holder(); self.server.shutdown(); self.server.server_close(); self.temp.cleanup()


class FrontendExecutorTest(unittest.TestCase):
    def run_case(self, behavior="pass", **kwargs):
        fixture=ExecutorFixture(behavior, **kwargs)
        try: return fixture, fixture.run()
        except Exception: fixture.close(); raise

    def post_terminal_fixture(self):
        fixture=ExecutorFixture(long_transaction_root=True)
        authority=fixture.use_real_zero_action_retirement()
        real_tool=authority["tool"]
        incomplete=fixture.root/"incomplete-retirement-control"/"generation-retirement.py"
        incomplete.parent.mkdir(mode=0o700)
        incomplete.write_bytes(real_tool.read_bytes());incomplete.chmod(0o600)
        fixture.env["RE7_RETIREMENT_TOOL"]=str(incomplete)
        fixture.env["RE7_RETIREMENT_TOOL_SHA256"]=digest(incomplete)
        launched=fixture.run()
        self.assertEqual(launched.returncode,0,(launched.stdout,launched.stderr))
        finalized=fixture.finalize()
        self.assertEqual(finalized.returncode,0,(finalized.stdout,finalized.stderr))
        fixture.env["RE7_RETIREMENT_TOOL"]=str(real_tool)
        fixture.env["RE7_RETIREMENT_TOOL_SHA256"]=digest(real_tool)
        request_path,request=fixture.post_terminal_retirement_request(authority)
        return fixture,authority,request_path,request

    def test_baseline_v7_is_explicitly_bound(self):
        self.assertEqual((ROOT/"scripts/ci/fixtures/a959-activation-v7.sha256").read_text().split()[0], BASELINE_SHA)
        self.assertIn(f"BASELINE_V7_SHA256={BASELINE_SHA}", SOURCE.read_text())

    def test_pm2_dump_environment_uses_top_level_then_pm2_env_for_all_processes(self):
        names = ("re7-whatsapp-agent", "re7-admin-front", "re7-whatsapp-web-worker")
        live = [pm2_row(name) for name in names]
        dump = [pm2_row(name) for name in names]
        for index, (live_row, dump_row) in enumerate(zip(live, dump), 1):
            value = f"value-{index}"
            live_row["pm2_env"]["NODE_ENV"] = value
            dump_row["NODE_ENV"] = value
        result, output = run_embedded_dump_comparator(live, dump)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(output["result"], "PM2_DUMP_VALID")
        self.assertEqual(set(output["processes"]), set(names))

    def test_pm2_dump_environment_preserves_false_empty_null_and_absence(self):
        names = ("re7-whatsapp-agent", "re7-admin-front", "re7-whatsapp-web-worker")
        live = [pm2_row(name) for name in names]
        dump = [pm2_row(name) for name in names]
        for live_row, dump_row in zip(live, dump):
            live_row.update(HOST=False, PORT="", META_APP_ID=None, ADMIN_TOKEN=0)
            live_row["pm2_env"].update(HOST=True, PORT="filled", META_APP_ID="filled", ADMIN_TOKEN=1)
            dump_row.update(HOST=False, PORT="", META_APP_ID=None, ADMIN_TOKEN=0)
            dump_row["pm2_env"].update(HOST="different", PORT="different", META_APP_ID="different", ADMIN_TOKEN=1)
            # CAMPAIGN_OPERATIONS_FILE is intentionally absent from both locations.
        result, output = run_embedded_dump_comparator(live, dump)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(output["result"], "PM2_DUMP_VALID")

    def test_pm2_dump_environment_real_value_difference_is_denied_for_every_process(self):
        names = ("re7-whatsapp-agent", "re7-admin-front", "re7-whatsapp-web-worker")
        for name in names:
            with self.subTest(name=name):
                live = [pm2_row(item) for item in names]
                dump = [pm2_row(item) for item in names]
                live_row = next(item for item in live if item["name"] == name)
                dump_row = next(item for item in dump if item["name"] == name)
                live_row["pm2_env"]["NODE_ENV"] = "production"
                dump_row["NODE_ENV"] = "development"
                result, output = run_embedded_dump_comparator(live, dump)
                self.assertNotEqual(result.returncode, 0)
                self.assertIsNone(output)
                self.assertIn(f"DUMP_ENVIRONMENT:{name}", result.stderr)

    def test_pm2_dump_environment_accepts_sanitized_incident_schema(self):
        fixture = json.loads(SANITIZED_PM2_DUMP_FIXTURE.read_text())
        self.assertEqual(fixture["incident"], "PREFINAL_DUMP_ENVIRONMENT:re7-admin-front")
        result, output = run_embedded_dump_comparator(fixture["live"], fixture["dump"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(output["result"], "PM2_DUMP_VALID")
        self.assertEqual(
            set(output["processes"]),
            {"re7-whatsapp-agent", "re7-admin-front", "re7-whatsapp-web-worker"},
        )

    def test_release_bindings_select_3e1e46f9_and_reject_previous_generation(self):
        source = SOURCE.read_text()
        assignments = dict(
            line.split("=", 1)
            for line in source.splitlines()
            if line.split("=", 1)[0] in {
                "TARGET", "RELEASE", "EXPECTED_PACKAGE", "RETURN_RELEASE"
            }
        )
        current = {
            "TARGET": "3e1e46f9d9be2fe7a1562e8721e8f647d7c37ae4",
            "RELEASE": "immutable-3e1e46f9-external-20261212T140841Z",
            "EXPECTED_PACKAGE": "bcd8668f581e76b987ec88dbbbb28d818d396f390cfec13964537d8e861f60d1",
            "RETURN_RELEASE": "immutable-cb2cb40e-external-20261211T022825Z",
        }
        previous = {
            "TARGET": "ef3a212862c9a1fd2c46a420df7095327f3c9d7f",
            "RELEASE": "immutable-ef3a2128-vps-20261028T001820Z",
            "EXPECTED_PACKAGE": "3665323dfbdbd4233fd4a87034b3520f4077c7c3a934506c4aee40981c829af7",
            "RETURN_RELEASE": "immutable-708f018c-vps-20261027T152109Z",
        }
        for name, value in current.items():
            self.assertEqual(assignments[name], value)
        for name, value in previous.items():
            self.assertNotEqual(assignments[name], value)

    def test_executor_has_no_private_binding_dependency(self):
        source = SOURCE.read_text()
        self.assertNotIn("RE7_CANDIDATE_REQUEST", source)
        self.assertNotIn("RE7_ROLLBACK_REQUEST", source)
        self.assertNotIn("validate-pair", source)
        self.assertIn("wait-existing-readiness", source)

    def test_pass_and_delayed_listener_preserve_frontend_only_contract(self):
        for behavior in ("pass", "delayed"):
            f,r=self.run_case(behavior)
            try:
                self.assertEqual(r.returncode,0,(r.stdout,r.stderr));self.assertIn("AWAITING_ACCEPTANCE",r.stdout)
                state=json.loads((f.tx/"window-state.private.json").read_text());self.assertEqual(state["saveCount"],0)
                self.assertTrue(state["api"]["preserved"] and state["worker"]["preserved"] and state["guard"]["preserved"])
                preflight=json.loads((f.tx/"preflight-authority.private.json").read_text())
                self.assertEqual(preflight["schemaVersion"],2)
                self.assertEqual(preflight["kind"],"CONVERTA_FRONTEND_ONLY_PREFLIGHT_AUTHORITY_V2")
                self.assertEqual(preflight["promotionComponents"],["frontend"])
                self.assertEqual(preflight["packageComponents"],["api","frontend"])
                self.assertEqual(preflight["returnRelease"],f.rollback.name)
                endpoint=json.loads((f.tx/"lock-handoff-endpoint-preflight.private.json").read_text())
                self.assertEqual(endpoint["result"],"PASS")
                self.assertEqual(endpoint["addressMode"],"AUTHENTICATED_TRANSACTION_ROOT_RELATIVE")
                self.assertEqual(endpoint["transferBasenameBytes"],26)
                self.assertFalse((f.tx/".lock-transfer.preflight.sock").exists())
                for suffix in ("report.private.json","stdout.private.txt","stderr.private.txt"): self.assertTrue((f.tx/f"candidate-readiness.{suffix}").is_file())
            finally:f.close()

    def test_activate_requires_exact_preflight_authority_before_selection(self):
        f=ExecutorFixture()
        try:
            denied=subprocess.run(
                [str(f.script),"activate"],env=f.env,text=True,
                capture_output=True,timeout=12)
            self.assertNotEqual(denied.returncode,0)
            self.assertFalse((f.tx/"selection-intent.private.json").exists())
            prepared=subprocess.run(
                [str(f.script),"preflight"],env=f.env,text=True,
                capture_output=True,timeout=12)
            self.assertEqual(prepared.returncode,0,(prepared.stdout,prepared.stderr))
            authority=f.tx/"preflight-authority.private.json"
            original=authority.read_bytes()
            authorized_sha=digest(authority)
            authority.write_bytes(original+b" ")
            f.env["RE7_PREFLIGHT_AUTHORITY_SHA256"]=authorized_sha
            denied=subprocess.run(
                [str(f.script),"activate"],env=f.env,text=True,
                capture_output=True,timeout=12)
            self.assertNotEqual(denied.returncode,0)
            self.assertFalse((f.tx/"selection-intent.private.json").exists())
        finally:f.close()

    def test_pre_sample_predicate_mismatch_missing_and_timeout_all_rollback(self):
        expected={"deny":"readiness_pm2_lexical_identity","mismatch":"READINESS_OBSERVABILITY_DEFECT","missing":"READINESS_OBSERVABILITY_DEFECT","timeout":"READINESS_OBSERVABILITY_DEFECT","readiness-fsync-failure":"READINESS_OBSERVABILITY_DEFECT:candidate-readiness:stdout_fsync_failed","guard-drift":"final_preservation"}
        for behavior,predicate in expected.items():
            f,r=self.run_case(behavior)
            try:
                self.assertNotEqual(r.returncode,0,(behavior,r.stdout,r.stderr));state=json.loads((f.tx/"window-state.private.json").read_text())
                incomplete = behavior in {"guard-drift", "readiness-fsync-failure"}
                self.assertEqual(state["state"],"ROLLBACK_INCOMPLETE" if incomplete else "ROLLED_BACK");self.assertIn(predicate,state["failurePredicate"])
                self.assertEqual((f.current/"frontend").resolve(),f.rollback/"frontend-runtime")
                if behavior=="timeout":
                    self.assertIn("partial stdout",(f.tx/"candidate-readiness.stdout.private.txt").read_text())
                    self.assertIn("partial stderr",(f.tx/"candidate-readiness.stderr.private.txt").read_text())
            finally:f.close()

    def test_failure_after_atomic_replace_uses_observed_state_and_rolls_back(self):
        f,r=self.run_case("post-select-failure")
        try:
            self.assertNotEqual(r.returncode,0)
            state=json.loads((f.tx/"window-state.private.json").read_text())
            self.assertEqual(state["state"],"ROLLED_BACK")
            self.assertNotEqual(state["state"],"DENIED_BEFORE_MUTATION")
            self.assertEqual((f.current/"frontend").resolve(),f.rollback/"frontend-runtime")
            self.assertEqual(int(f.counter.read_text()),8)
        finally:f.close()

    def test_guard_api_page_and_stable_path_denials_publish_receipts(self):
        cases=[{"guard_open":False},{"fail_path":"/health"},{"fail_path":"/app/inbox"}]
        for kwargs in cases:
            f,r=self.run_case(**kwargs)
            try:
                self.assertNotEqual(r.returncode,0);state=json.loads((f.tx/"window-state.private.json").read_text())
                self.assertIn(state["state"],{"DENIED_BEFORE_MUTATION","ROLLED_BACK"})
            finally:f.close()
        for mutation in ("tasks", "fault"):
            f=ExecutorFixture()
            if mutation=="tasks":
                value=json.loads(f.guard.read_text());value["tasks"]={"synthetic":{}};f.guard.write_text(json.dumps(value)+"\n")
            else:
                Path(str(f.guard)+".uncertain").write_text("fault\n")
            try:
                r=f.run();self.assertNotEqual(r.returncode,0);self.assertEqual(json.loads((f.tx/"window-state.private.json").read_text())["state"],"DENIED_BEFORE_MUTATION")
            finally:f.close()
        f=ExecutorFixture();(f.current/"frontend").unlink();(f.current/"frontend").write_text("not a symlink")
        try:
            r=f.run();self.assertNotEqual(r.returncode,0)
            state=json.loads((f.tx/"window-state.private.json").read_text())
            self.assertEqual(state["state"],"ROLLBACK_INCOMPLETE")
            self.assertTrue((f.tx/"lock-holder.private.json").is_file())
        finally:f.close()

    def test_absent_lock_is_created_bound_and_symlink_denies(self):
        f=ExecutorFixture()
        try:
            r=f.run();self.assertEqual(r.returncode,0,(r.stdout,r.stderr))
            self.assertTrue(f.lock.is_file());self.assertFalse(f.lock.is_symlink())
            self.assertEqual(f.lock.stat().st_mode & 0o777,0o600)
            self.assertTrue(f.lock.read_bytes().startswith(b"CONVERTA_FRONTEND_ONLY_V1:"))
        finally:f.close()
        denied=ExecutorFixture();denied.lock.symlink_to(denied.dump)
        try:
            r=denied.run();self.assertNotEqual(r.returncode,0);self.assertFalse(denied.tx.exists())
        finally:denied.close()

    def test_control_or_verifier_tamper_denies_before_selection(self):
        for name in ("pm2-definition-control.py","converta-release.py"):
            f=ExecutorFixture();(f.control/"scripts"/name).write_text("tampered\n")
            try:
                r=f.run();self.assertNotEqual(r.returncode,0);self.assertEqual((f.current/"frontend").resolve(),f.rollback/"frontend-runtime")
                self.assertEqual(json.loads((f.tx/"window-state.private.json").read_text())["state"],"DENIED_BEFORE_MUTATION")
            finally:f.close()

    def test_generation_contract_or_retirement_intent_drift_denies_before_selection(self):
        for name in ("generation_contract", "retirement_intent"):
            f=ExecutorFixture();Path(getattr(f,name)).write_text('{"tampered":true}\n')
            try:
                r=f.run();self.assertNotEqual(r.returncode,0);self.assertEqual((f.current/"frontend").resolve(),f.rollback/"frontend-runtime")
                self.assertEqual(json.loads((f.tx/"window-state.private.json").read_text())["state"],"DENIED_BEFORE_MUTATION")
            finally:f.close()

    def test_finalize_success_runs_one_save_and_one_retirement(self):
        f,r=self.run_case()
        try:
            self.assertEqual(r.returncode,0,(r.stdout,r.stderr))
            result=f.finalize()
            self.assertEqual(result.returncode,0,(result.stdout,result.stderr))
            self.assertIn("FRONTEND_FINALIZATION_CONTINUATION_PASS",result.stdout)
            self.assertEqual(json.loads((f.tx/"window-state.private.json").read_text())["state"],"DEPLOYED_SANITIZED")
            self.assertEqual(f.save_counter.read_text(),"1")
            self.assertEqual(f.retirement_counter.read_text(),"1")
            marker=json.loads((f.release/"DEPLOYED").read_text())
            self.assertEqual(marker["accepted"],"ACEITE TÉCNICO PASS")
            self.assertEqual(marker["acceptanceSha256"],digest(f.tx/"acceptance.private.txt"))
            self.assertEqual(json.loads((f.tx/"window-state.private.json").read_text())["state"],"DEPLOYED_SANITIZED")
            operational=json.loads((f.tx/"generation-operational.final.private.json").read_text())
            self.assertIn("immutable-api-preserved",operational["activeReleases"])
            self.assertIn(f.rollback.name,operational["activeReleases"])
            self.assertIn(f.release.name,operational["activeReleases"])
            self.assertNotIn("immutable-api-preserved",operational["rollbackReleases"])
            self.assertEqual(int(f.counter.read_text()),8)
        finally:f.close()

    def test_composed_real_zero_action_retirement_uses_transferred_lock_and_closes(self):
        f=ExecutorFixture(long_transaction_root=True,
                          physical_preserved_components=True)
        try:
            self.assertGreaterEqual(len(str(f.tx)),130)
            self.assertGreater(len(str(f.tx/"lock-transfer.private.sock")),107)
            authority=f.use_real_zero_action_retirement()
            private_overlay=f.api_preserved/"api-runtime/.data/tenant-state.private"
            private_overlay_before=(private_overlay.stat().st_dev,
                                    private_overlay.stat().st_ino,
                                    private_overlay.read_bytes())
            api_target_before=(f.current/"api").resolve()
            worker_target_before=(f.current/"worker").resolve()
            launched=f.run()
            self.assertEqual(launched.returncode,0,(launched.stdout,launched.stderr))
            cache_entry=(f.release/"frontend-runtime/.next/cache/images/"
                         "frontendonlycachekey01/qualified-image-entry.webp")
            cache_entry.parent.mkdir(parents=True,mode=0o755)
            cache_entry.write_bytes(b"qualified frontend cache\n")
            cache_entry.chmod(0o644)
            holder=json.loads((f.tx/"lock-holder.private.json").read_text())
            self.assertEqual(holder["schemaVersion"],2)
            self.assertEqual(holder["transferPath"],str(f.tx/"lock-transfer.private.sock"))
            self.assertTrue(Path(holder["transferPath"]).is_socket())
            self.assertEqual(len(list(f.tx.glob("lock-holder-diagnostic.*.private.txt"))), 1)
            closed=f.finalize()
            self.assertEqual(closed.returncode,0,(closed.stdout,closed.stderr))
            terminal=json.loads((f.tx/"window-state.private.json").read_text())
            self.assertEqual((terminal["state"],terminal["saveCount"]),
                             ("DEPLOYED_SANITIZED",1))
            receipt=json.loads((authority["receipt"]/"execution-receipt.private.json").read_text())
            review=json.loads(authority["review"].read_text())
            self.assertEqual(receipt["state"],"DEPLOYED_SANITIZED")
            self.assertEqual(receipt["attemptedCommands"],0)
            self.assertEqual(receipt["completedCommands"],0)
            self.assertEqual(review["state"],"SANITIZED")
            self.assertEqual(json.loads(authority["intent"].read_text())["commands"],[])
            self.assertEqual(authority["commands"].read_bytes(),b"")
            self.assertEqual(f.save_counter.read_text(),"1")
            self.assertTrue((f.release/"DEPLOYED").is_file())
            self.assertFalse(f.lock.exists())
            self.assertEqual((f.current/"api").resolve(),api_target_before)
            self.assertEqual((f.current/"worker").resolve(),worker_target_before)
            self.assertEqual((private_overlay.stat().st_dev,
                              private_overlay.stat().st_ino,
                              private_overlay.read_bytes()),private_overlay_before)
            self.assertTrue(cache_entry.is_file())
            operational=json.loads(
                (f.tx/"generation-operational.final.private.json").read_text())
            self.assertIn(f.api_preserved.name,operational["activeReleases"])
            self.assertIn(f.worker_preserved.name,operational["activeReleases"])
            self.assertIn(f.release.name,operational["activeReleases"])
            transfers=list(f.tx.glob("lock-transfer.*.private.json"))
            self.assertEqual(len(transfers),1)
            self.assertEqual(json.loads(transfers[0].read_text())["state"],
                             "LOCK_TRANSFER_COMMITTED")
        finally:f.close()

    def test_holder_bind_failure_preserves_private_errno_diagnostic_and_rolls_back(self):
        f,r=self.run_case("holder-bind-failure")
        try:
            self.assertNotEqual(r.returncode,0)
            state=json.loads((f.tx/"window-state.private.json").read_text())
            self.assertEqual(state["state"],"ROLLED_BACK")
            self.assertTrue(state["restored"])
            diagnostics=list(f.tx.glob("lock-holder-diagnostic.*.private.txt"))
            self.assertEqual(len(diagnostics),1)
            diagnostic=diagnostics[0]
            self.assertEqual(diagnostic.stat().st_mode & 0o777,0o600)
            self.assertIn("LOCK_HOLDER_DENY:OSError:errno=36",diagnostic.read_text())
            self.assertFalse((f.tx/"lock-transfer.private.sock").exists())
        finally:f.close()

    def test_wrapper_denies_holder_endpoint_outside_authenticated_transaction(self):
        f,r=self.run_case()
        original=None
        try:
            self.assertEqual(r.returncode,0,(r.stdout,r.stderr))
            holder_path=f.tx/"lock-holder.private.json"
            original=holder_path.read_bytes()
            holder=json.loads(original)
            holder["transferPath"]=str(f.root/"outside.sock")
            holder_path.write_text(json.dumps(holder,sort_keys=True,separators=(",",":"))+"\n")
            holder_path.chmod(0o600)
            denied=f.finalize()
            self.assertNotEqual(denied.returncode,0)
            self.assertIn("holder_endpoint_path",denied.stderr)
            self.assertEqual(f.save_counter.read_text(),"0")
            self.assertTrue(f.lock.exists())
        finally:
            if original is not None and (f.tx/"lock-holder.private.json").exists():
                (f.tx/"lock-holder.private.json").write_bytes(original)
                (f.tx/"lock-holder.private.json").chmod(0o600)
            f.close()

    def test_terminal_rollback_lock_closure_preserves_state_and_allows_independent_transaction(self):
        f,r=self.run_case("holder-bind-failure")
        try:
            self.assertNotEqual(r.returncode,0)
            old_tx=f.tx
            old_state=(old_tx/"window-state.private.json").read_bytes()
            old_binding=f.lock.read_bytes()
            closed=f.close_rolled_back_lock()
            self.assertEqual(closed.returncode,0,(closed.stdout,closed.stderr))
            self.assertIn("ROLLED_BACK_LOCK_RELEASED",closed.stdout)
            self.assertFalse(f.lock.exists())
            self.assertEqual((old_tx/"window-state.private.json").read_bytes(),old_state)
            attempt=json.loads((old_tx/"rolled-back-lock-release-attempt.private.json").read_text())
            receipt=json.loads((old_tx/"rolled-back-lock-release-receipt.private.json").read_text())
            self.assertEqual(attempt["state"],"ROLLED_BACK_LOCK_RELEASE_ATTEMPT")
            self.assertEqual(receipt["state"],"ROLLED_BACK_LOCK_RELEASED")
            self.assertEqual(attempt["lockInode"],receipt["lockInode"])
            f.tx=f.root/"independent-successor-transaction"
            f.env["RE7_TRANSACTION_ROOT"]=str(f.tx)
            successor=subprocess.run(
                [str(f.script),"preflight"],env=f.env,text=True,
                capture_output=True,timeout=12)
            self.assertEqual(successor.returncode,0,(successor.stdout,successor.stderr))
            self.assertIn("PREFLIGHT_PASS",successor.stdout)
            self.assertNotEqual(f.lock.read_bytes(),old_binding)
            self.assertEqual((old_tx/"window-state.private.json").read_bytes(),old_state)
        finally:f.close()

    def test_finalize_preserves_api_and_updates_frontend_immediate_rollback(self):
        f=ExecutorFixture()
        try:
            operational=json.loads(f.retirement_operational.read_text())
            operational["rollbackReleases"]=["immutable-api-return","immutable-frontend-old"]
            operational["immediateRollbackReleases"]={
                "api":"immutable-api-return","frontend":"immutable-frontend-old"}
            f.retirement_operational.write_text(json.dumps(operational,sort_keys=True)+"\n")
            f.env["RE7_RETIREMENT_OPERATIONAL_STATE_SHA256"]=digest(f.retirement_operational)
            r=f.run();self.assertEqual(r.returncode,0,(r.stdout,r.stderr))
            result=f.finalize();self.assertEqual(result.returncode,0,(result.stdout,result.stderr))
            final=json.loads((f.tx/"generation-operational.final.private.json").read_text())
            self.assertEqual(final["immediateRollbackReleases"],{
                "api":"immutable-api-return","frontend":f.rollback.name})
            self.assertIn("immutable-frontend-old",final["rollbackReleases"])
        finally:f.close()

    def test_three_component_graph_preserves_accumulated_rollbacks_and_worker(self):
        f=ExecutorFixture()
        try:
            operational=json.loads(f.retirement_operational.read_text())
            operational["rollbackReleases"]=[f.rollback.name,"immutable-api-return",
                                               "immutable-worker-return","historical"]
            operational["immediateRollbackReleases"]={
                "api":"immutable-api-return","frontend":f.rollback.name,
                "worker":"immutable-worker-return"}
            f.retirement_operational.write_text(json.dumps(operational,sort_keys=True)+"\n")
            f.env["RE7_RETIREMENT_OPERATIONAL_STATE_SHA256"]=digest(f.retirement_operational)
            launched=f.run();self.assertEqual(launched.returncode,0,(launched.stdout,launched.stderr))
            closed=f.finalize();self.assertEqual(closed.returncode,0,(closed.stdout,closed.stderr))
            final=json.loads((f.tx/"generation-operational.final.private.json").read_text())
            self.assertEqual(final["immediateRollbackReleases"],{
                "api":"immutable-api-return","frontend":f.rollback.name,
                "worker":"immutable-worker-return"})
            self.assertIn("historical",final["rollbackReleases"])
        finally:f.close()

    def test_legacy_graph_denies_frontend_only_before_selection(self):
        f=ExecutorFixture()
        try:
            operational=json.loads(f.retirement_operational.read_text())
            operational.pop("immediateRollbackReleases")
            f.retirement_operational.write_text(json.dumps(operational,sort_keys=True)+"\n")
            f.env["RE7_RETIREMENT_OPERATIONAL_STATE_SHA256"]=digest(f.retirement_operational)
            result=f.run()
            self.assertNotEqual(result.returncode,0,(result.stdout,result.stderr))
            self.assertIn("ROLLBACK_ROLE_LEGACY_TRANSITION_REQUIRED",result.stderr)
            self.assertEqual((f.current/"frontend").resolve(),f.rollback/"frontend-runtime")
            self.assertFalse((f.tx/"selection-intent.private.json").exists())
        finally:f.close()

    def test_two_partial_activations_require_reconciliation_and_preserve_api_return(self):
        first=ExecutorFixture()
        historical="immutable-frontend-historical-return"
        try:
            operational=json.loads(first.retirement_operational.read_text())
            operational["rollbackReleases"]=["immutable-api-return",historical]
            operational["immediateRollbackReleases"]={
                "api":"immutable-api-return","frontend":historical}
            first.retirement_operational.write_text(json.dumps(operational,sort_keys=True)+"\n")
            first.env["RE7_RETIREMENT_OPERATIONAL_STATE_SHA256"]=digest(first.retirement_operational)
            launched=first.run();self.assertEqual(launched.returncode,0,(launched.stdout,launched.stderr))
            closed=first.finalize();self.assertEqual(closed.returncode,0,(closed.stdout,closed.stderr))
            after_first=json.loads((first.tx/"generation-operational.final.private.json").read_text())
            self.assertEqual(after_first["immediateRollbackReleases"],{
                "api":"immutable-api-return","frontend":first.rollback.name})
            self.assertIn(historical,after_first["rollbackReleases"])
        finally:first.close()

        blocked=ExecutorFixture()
        try:
            current=json.loads(blocked.retirement_operational.read_text())
            for key in ("rollbackReleases","immediateRollbackReleases","supersededCandidates"):
                current[key]=after_first[key]
            current["immediateRollbackReleases"]["frontend"]="immutable-unprotected-return"
            blocked.retirement_operational.write_text(json.dumps(current,sort_keys=True)+"\n")
            blocked.env["RE7_RETIREMENT_OPERATIONAL_STATE_SHA256"]=digest(blocked.retirement_operational)
            denied=blocked.run();self.assertNotEqual(denied.returncode,0)
            self.assertIn("ROLLBACK_ROLE_RECONCILIATION_REQUIRED",denied.stderr)
            self.assertEqual((blocked.current/"frontend").resolve(),blocked.rollback/"frontend-runtime")
        finally:blocked.close()

        second=ExecutorFixture()
        try:
            reconciled=json.loads(second.retirement_operational.read_text())
            reconciled["immediateRollbackReleases"]={
                "api":"immutable-api-return","frontend":second.rollback.name}
            reconciled["rollbackReleases"]=["immutable-api-return",second.rollback.name]
            reconciled["supersededCandidates"]=sorted(set(
                reconciled["supersededCandidates"]+[historical]))
            second.retirement_operational.write_text(json.dumps(reconciled,sort_keys=True)+"\n")
            second.env["RE7_RETIREMENT_OPERATIONAL_STATE_SHA256"]=digest(second.retirement_operational)
            launched=second.run();self.assertEqual(launched.returncode,0,(launched.stdout,launched.stderr))
            closed=second.finalize();self.assertEqual(closed.returncode,0,(closed.stdout,closed.stderr))
            after_second=json.loads((second.tx/"generation-operational.final.private.json").read_text())
            self.assertEqual(after_second["immediateRollbackReleases"]["api"],"immutable-api-return")
            self.assertIn(historical,after_second["supersededCandidates"])
        finally:second.close()

    def test_finalize_retention_failure_is_deployed_incomplete(self):
        f,r=self.run_case()
        try:
            self.assertEqual(r.returncode,0,(r.stdout,r.stderr))
            result=f.finalize("fail")
            self.assertEqual(result.returncode,0,(result.stdout,result.stderr))
            self.assertIn("FRONTEND_FINALIZATION_CONTINUATION_PASS",result.stdout)
            self.assertEqual(json.loads((f.tx/"window-state.private.json").read_text())["state"],"DEPLOYED_RETENTION_INCOMPLETE")
            self.assertEqual(f.save_counter.read_text(),"1")
            self.assertEqual(f.retirement_counter.read_text(),"1")
            self.assertEqual(int(f.counter.read_text()),8)
            self.assertFalse(f.lock.exists())
            transfers=list(f.tx.glob("lock-transfer.*.private.json"))
            self.assertEqual(len(transfers),1)
            self.assertEqual(json.loads(transfers[0].read_text())["state"],"LOCK_TRANSFER_COMMITTED")
            self.assertEqual((f.tx/"continuation-finalize-attempt-01.exit.private.txt").read_text(),"0\n")
        finally:f.close()

    def test_post_terminal_real_zero_action_retires_once_releases_lock_and_denies_replay(self):
        f=ExecutorFixture(long_transaction_root=True)
        try:
            authority=f.use_real_zero_action_retirement()
            real_tool=authority["tool"]
            incomplete=f.root/"incomplete-retirement-control"/"generation-retirement.py"
            incomplete.parent.mkdir(mode=0o700)
            incomplete.write_bytes(real_tool.read_bytes());incomplete.chmod(0o600)
            f.env["RE7_RETIREMENT_TOOL"]=str(incomplete)
            f.env["RE7_RETIREMENT_TOOL_SHA256"]=digest(incomplete)
            launched=f.run();self.assertEqual(launched.returncode,0,(launched.stdout,launched.stderr))
            finalized=f.finalize();self.assertEqual(finalized.returncode,0,(finalized.stdout,finalized.stderr))
            terminal_before=(f.tx/"window-state.private.json").read_bytes()
            self.assertEqual(json.loads(terminal_before)["state"],"DEPLOYED_RETENTION_INCOMPLETE")
            self.assertFalse((authority["receipt"]/"execution-receipt.private.json").exists())
            self.assertFalse(f.lock.exists())
            f.env["RE7_RETIREMENT_TOOL"]=str(real_tool)
            f.env["RE7_RETIREMENT_TOOL_SHA256"]=digest(real_tool)
            request_path,_=f.post_terminal_retirement_request(authority)
            resolved=f.resolve_post_terminal_retirement(request_path)
            self.assertEqual(resolved.returncode,0,(resolved.stdout,resolved.stderr))
            self.assertIn("FRONTEND_POST_TERMINAL_RETIREMENT_PASS",resolved.stdout)
            receipt=json.loads((authority["receipt"]/"execution-receipt.private.json").read_text())
            self.assertEqual((receipt["attemptedCommands"],receipt["completedCommands"]),(0,0))
            self.assertEqual(receipt["removedPaths"],[])
            self.assertEqual((f.tx/"window-state.private.json").read_bytes(),terminal_before)
            self.assertFalse(f.lock.exists())
            replay=f.resolve_post_terminal_retirement(request_path)
            self.assertNotEqual(replay.returncode,0)
            self.assertIn("retirement_resolution_already_completed",replay.stderr)
            self.assertEqual(f.save_counter.read_text(),"1")
        finally:f.close()

    def test_pre_effect_parent_denial_succeeds_once_with_real_retirement_and_closure_contracts(self):
        f=ExecutorFixture(long_transaction_root=True)
        try:
            authority=f.use_real_zero_action_retirement()
            real_tool=authority["tool"]
            incomplete=f.root/"incomplete-retirement-control"/"generation-retirement.py"
            incomplete.parent.mkdir(mode=0o700)
            incomplete.write_bytes(real_tool.read_bytes());incomplete.chmod(0o600)
            f.env["RE7_RETIREMENT_TOOL"]=str(incomplete)
            f.env["RE7_RETIREMENT_TOOL_SHA256"]=digest(incomplete)
            launched=f.run();self.assertEqual(launched.returncode,0,(launched.stdout,launched.stderr))
            finalized=f.finalize();self.assertEqual(finalized.returncode,0,(finalized.stdout,finalized.stderr))
            f.env["RE7_RETIREMENT_TOOL"]=str(real_tool)
            f.env["RE7_RETIREMENT_TOOL_SHA256"]=digest(real_tool)
            predecessor_path,predecessor,outputs=f.seed_real_pre_effect_retirement_denial(authority)
            self.assertEqual(f.assert_pre_effect.returncode,2)
            self.assertEqual(f.assert_pre_effect.stdout,b"")
            self.assertEqual(f.assert_pre_effect.stderr,
                b"GENERATION_RETIREMENT_DENY:evidence_destination_parent_missing:deploy-lock-v2-receipts\n")
            old_evidence={path:(path.read_bytes(),path.stat().st_ino) for path in
                (predecessor_path,Path(predecessor["attemptOutput"]),
                 Path(predecessor["executionOutput"]),*outputs.values())}
            request_path,request=f.pre_effect_successor_request(
                authority,predecessor_path,predecessor,outputs)
            resolved=f.resolve_post_terminal_retirement(request_path)
            self.assertEqual(resolved.returncode,0,(resolved.stdout,resolved.stderr))
            receipt=Path(request["receiptRoot"])/"execution-receipt.private.json"
            journal=Path(request["receiptRoot"])/"command-results.private.jsonl"
            value=json.loads(receipt.read_text())
            self.assertEqual((value["attemptedCommands"],value["completedCommands"]),(0,0))
            self.assertEqual(value["removedPaths"],[]);self.assertEqual(journal.read_bytes(),b"")
            review=json.loads(Path(request["reviewOutput"]).read_text())
            self.assertEqual(review["evidenceSha256"],digest(receipt))
            self.assertFalse(f.lock.exists())
            for path,before in old_evidence.items():
                self.assertEqual((path.read_bytes(),path.stat().st_ino),before)
            replay=f.resolve_post_terminal_retirement(request_path)
            self.assertNotEqual(replay.returncode,0)
            self.assertIn("retirement_resolution_already_completed",replay.stderr)
            self.assertEqual(f.save_counter.read_text(),"1")
        finally:f.close()

    def test_pre_effect_succession_denies_tampered_history_without_materializing_parent(self):
        f=ExecutorFixture(long_transaction_root=True)
        try:
            authority=f.use_real_zero_action_retirement()
            real_tool=authority["tool"]
            incomplete=f.root/"incomplete-retirement-control"/"generation-retirement.py"
            incomplete.parent.mkdir(mode=0o700)
            incomplete.write_bytes(real_tool.read_bytes());incomplete.chmod(0o600)
            f.env["RE7_RETIREMENT_TOOL"]=str(incomplete);f.env["RE7_RETIREMENT_TOOL_SHA256"]=digest(incomplete)
            self.assertEqual(f.run().returncode,0);self.assertEqual(f.finalize().returncode,0)
            f.env["RE7_RETIREMENT_TOOL"]=str(real_tool);f.env["RE7_RETIREMENT_TOOL_SHA256"]=digest(real_tool)
            predecessor_path,predecessor,outputs=f.seed_real_pre_effect_retirement_denial(authority)
            request_path,request=f.pre_effect_successor_request(authority,predecessor_path,predecessor,outputs)
            outputs["Stderr"].write_text("GENERATION_RETIREMENT_DENY:other\n")
            denied=f.resolve_post_terminal_retirement(request_path)
            self.assertNotEqual(denied.returncode,0)
            self.assertIn("predecessor_execution_evidence",denied.stderr)
            self.assertFalse(Path(request["receiptRoot"]).parent.exists())
            self.assertFalse(Path(request["executionOutput"]).exists())
            self.assertTrue(f.lock.exists())
        finally:f.close()

    def test_schema4_consumes_real_pr491_denial_and_resumes_each_durable_boundary(self):
        f=ExecutorFixture(long_transaction_root=True)
        try:
            authority=f.use_real_zero_action_retirement()
            real_tool=authority["tool"]
            incomplete=f.root/"incomplete-retirement-control"/"generation-retirement.py"
            incomplete.parent.mkdir(mode=0o700)
            incomplete.write_bytes(real_tool.read_bytes());incomplete.chmod(0o600)
            f.env["RE7_RETIREMENT_TOOL"]=str(incomplete)
            f.env["RE7_RETIREMENT_TOOL_SHA256"]=digest(incomplete)
            self.assertEqual(f.run().returncode,0);self.assertEqual(f.finalize().returncode,0)
            f.env["RE7_RETIREMENT_TOOL"]=str(real_tool)
            f.env["RE7_RETIREMENT_TOOL_SHA256"]=digest(real_tool)
            (predecessor_path,predecessor,outputs,predecessor_wrapper,
             expected_blob,denied)=f.run_predecessor_wrapper_pre_effect_denial(authority)
            self.assertEqual(digest(predecessor_wrapper),hashlib.sha256(
                subprocess.check_output(["git","show",
                    f"{PR491_CONTROL_COMMIT}:scripts/frontend-finalization-continuation.py"],
                    cwd=ROOT)).hexdigest())
            self.assertEqual(subprocess.check_output(["git","hash-object",str(predecessor_wrapper)],
                cwd=ROOT,text=True).strip(),expected_blob)
            self.assertEqual(denied.returncode,2,(denied.stdout,denied.stderr))
            self.assertIn("retirement_exit:2",denied.stderr)
            self.assertEqual(outputs["Stdout"].read_bytes(),b"")
            self.assertEqual(outputs["Stderr"].read_bytes(),
                b"GENERATION_RETIREMENT_DENY:evidence_destination_parent_missing:deploy-lock-v2-receipts\n")
            self.assertEqual(outputs["Exit"].read_bytes(),b"2\n")
            request_path,request=f.pre_effect_successor_request(
                authority,predecessor_path,predecessor,outputs)

            f.env["RE7_TEST_FAIL_AFTER_PARENT_MATERIALIZATION"]="1"
            after_parent=f.resolve_post_terminal_retirement(request_path)
            self.assertNotEqual(after_parent.returncode,0)
            self.assertIn("isolated_failure_after_parent_materialization",after_parent.stderr)
            self.assertTrue(Path(request["parentMaterializationReceiptOutput"]).exists())
            self.assertFalse(Path(request["executionOutput"]).exists())
            f.env.pop("RE7_TEST_FAIL_AFTER_PARENT_MATERIALIZATION")

            f.env["RE7_TEST_FAIL_AFTER_POST_TERMINAL_RECEIPT"]="1"
            after_receipt=f.resolve_post_terminal_retirement(request_path)
            self.assertNotEqual(after_receipt.returncode,0)
            self.assertIn("isolated_failure_after_retirement_receipt",after_receipt.stderr)
            receipt=Path(request["receiptRoot"])/"execution-receipt.private.json"
            receipt_identity=(receipt.read_bytes(),receipt.stat().st_ino,receipt.stat().st_mtime_ns)
            self.assertTrue(f.lock.exists())
            f.env.pop("RE7_TEST_FAIL_AFTER_POST_TERMINAL_RECEIPT")

            f.env["RE7_TEST_FAIL_AFTER_POST_TERMINAL_LOCK_RELEASE"]="1"
            after_release=f.resolve_post_terminal_retirement(request_path)
            self.assertNotEqual(after_release.returncode,0)
            self.assertIn("isolated_failure_after_retirement_lock_release",after_release.stderr)
            self.assertFalse(f.lock.exists())
            self.assertFalse(Path(request["resolutionReceiptOutput"]).exists())
            f.env.pop("RE7_TEST_FAIL_AFTER_POST_TERMINAL_LOCK_RELEASE")

            completed=f.resolve_post_terminal_retirement(request_path)
            self.assertEqual(completed.returncode,0,(completed.stdout,completed.stderr))
            self.assertEqual((receipt.read_bytes(),receipt.stat().st_ino,receipt.stat().st_mtime_ns),
                             receipt_identity)
            self.assertTrue(Path(request["resolutionReceiptOutput"]).exists())
            replay=f.resolve_post_terminal_retirement(request_path)
            self.assertNotEqual(replay.returncode,0)
            self.assertIn("retirement_resolution_already_completed",replay.stderr)
            self.assertEqual(f.save_counter.read_text(),"1")
        finally:f.close()

    def test_schema4_requires_distinct_authorization_and_durable_parent_receipt(self):
        f=ExecutorFixture(long_transaction_root=True)
        try:
            authority=f.use_real_zero_action_retirement()
            real_tool=authority["tool"]
            incomplete=f.root/"incomplete-retirement-control"/"generation-retirement.py"
            incomplete.parent.mkdir(mode=0o700)
            incomplete.write_bytes(real_tool.read_bytes());incomplete.chmod(0o600)
            f.env["RE7_RETIREMENT_TOOL"]=str(incomplete);f.env["RE7_RETIREMENT_TOOL_SHA256"]=digest(incomplete)
            self.assertEqual(f.run().returncode,0);self.assertEqual(f.finalize().returncode,0)
            f.env["RE7_RETIREMENT_TOOL"]=str(real_tool);f.env["RE7_RETIREMENT_TOOL_SHA256"]=digest(real_tool)
            predecessor_path,predecessor,outputs=f.seed_real_pre_effect_retirement_denial(authority)
            request_path,request=f.pre_effect_successor_request(authority,predecessor_path,predecessor,outputs)
            original=request_path.read_bytes()
            same=dict(request);same["authorization"]=predecessor["authorization"]
            same["authorizationSha256"]=predecessor["authorizationSha256"]
            request_path.write_text(json.dumps(same,sort_keys=True,separators=(",",":"))+"\n")
            denied=f.resolve_post_terminal_retirement(request_path)
            self.assertNotEqual(denied.returncode,0)
            self.assertIn("successor_authorization_not_distinct",denied.stderr)
            request_path.write_bytes(original);request_path.chmod(0o600)
            parent=Path(request["receiptRoot"]).parent;parent.mkdir(mode=0o700)
            denied_parent=f.resolve_post_terminal_retirement(request_path)
            self.assertNotEqual(denied_parent.returncode,0)
            self.assertIn("pre_effect_predicate_no_longer_reproducible",denied_parent.stderr)
            self.assertFalse(Path(request["executionOutput"]).exists())
            self.assertTrue(f.lock.exists())
        finally:f.close()

    def test_post_terminal_resolution_resumes_existing_receipt_without_repeating_retirement(self):
        f=ExecutorFixture(long_transaction_root=True)
        try:
            authority=f.use_real_zero_action_retirement()
            real_tool=authority["tool"]
            incomplete=f.root/"incomplete-retirement-control"/"generation-retirement.py"
            incomplete.parent.mkdir(mode=0o700)
            incomplete.write_bytes(real_tool.read_bytes());incomplete.chmod(0o600)
            f.env["RE7_RETIREMENT_TOOL"]=str(incomplete)
            f.env["RE7_RETIREMENT_TOOL_SHA256"]=digest(incomplete)
            launched=f.run();self.assertEqual(launched.returncode,0,(launched.stdout,launched.stderr))
            finalized=f.finalize();self.assertEqual(finalized.returncode,0,(finalized.stdout,finalized.stderr))
            request_path,request=f.post_terminal_retirement_request(authority)
            f.env["RE7_TEST_FAIL_AFTER_POST_TERMINAL_RECEIPT"]="1"
            interrupted=f.resolve_post_terminal_retirement(request_path)
            self.assertNotEqual(interrupted.returncode,0)
            self.assertIn("isolated_failure_after_retirement_receipt",interrupted.stderr)
            receipt=authority["receipt"]/"execution-receipt.private.json"
            receipt_before=(receipt.read_bytes(),receipt.stat().st_ino,receipt.stat().st_mtime_ns)
            self.assertTrue(f.lock.exists())
            f.env.pop("RE7_TEST_FAIL_AFTER_POST_TERMINAL_RECEIPT")
            resolved=f.resolve_post_terminal_retirement(request_path)
            self.assertEqual(resolved.returncode,0,(resolved.stdout,resolved.stderr))
            self.assertEqual((receipt.read_bytes(),receipt.stat().st_ino,receipt.stat().st_mtime_ns),receipt_before)
            self.assertFalse(f.lock.exists())
            self.assertEqual(f.save_counter.read_text(),"1")
        finally:f.close()

    def test_post_terminal_foreign_free_sentinel_is_preserved_and_denied(self):
        f,authority,request_path,_=self.post_terminal_fixture()
        try:
            f.lock.write_text("b"*64+"\n");f.lock.chmod(0o600)
            before=(f.lock.read_bytes(),f.lock.stat().st_dev,f.lock.stat().st_ino)
            denied=f.resolve_post_terminal_retirement(request_path)
            self.assertNotEqual(denied.returncode,0)
            self.assertIn("retirement_foreign_lock_without_attempt",denied.stderr)
            self.assertEqual((f.lock.read_bytes(),f.lock.stat().st_dev,f.lock.stat().st_ino),before)
            self.assertFalse((authority["receipt"]/"execution-receipt.private.json").exists())
        finally:f.close()

    def test_post_terminal_prepared_attempt_without_execution_resumes_safely(self):
        f,_,request_path,_=self.post_terminal_fixture()
        try:
            f.env["RE7_TEST_FAIL_AFTER_POST_TERMINAL_ATTEMPT"]="1"
            interrupted=f.resolve_post_terminal_retirement(request_path)
            self.assertNotEqual(interrupted.returncode,0)
            self.assertTrue((f.tx/"post-terminal-retirement-attempt.private.json").exists())
            self.assertFalse((f.tx/"post-terminal-retirement-execution.private.json").exists())
            f.env.pop("RE7_TEST_FAIL_AFTER_POST_TERMINAL_ATTEMPT")
            resumed=f.resolve_post_terminal_retirement(request_path)
            self.assertEqual(resumed.returncode,0,(resumed.stdout,resumed.stderr))
            self.assertFalse(f.lock.exists())
        finally:f.close()

    def test_post_terminal_attempt_denies_replaced_lock_identity(self):
        f,_,request_path,request=self.post_terminal_fixture()
        try:
            f.env["RE7_TEST_FAIL_AFTER_POST_TERMINAL_ATTEMPT"]="1"
            interrupted=f.resolve_post_terminal_retirement(request_path)
            self.assertNotEqual(interrupted.returncode,0)
            original=(f.lock.stat().st_dev,f.lock.stat().st_ino)
            replacement=f.lock.with_name("replacement-lock")
            replacement.write_text(request["intentSha256"]+"\n");replacement.chmod(0o600)
            f.lock.unlink();replacement.rename(f.lock)
            self.assertNotEqual((f.lock.stat().st_dev,f.lock.stat().st_ino),original)
            f.env.pop("RE7_TEST_FAIL_AFTER_POST_TERMINAL_ATTEMPT")
            denied=f.resolve_post_terminal_retirement(request_path)
            self.assertNotEqual(denied.returncode,0)
            self.assertIn("retirement_resolution_attempt",denied.stderr)
            self.assertTrue(f.lock.exists())
        finally:f.close()

    def test_post_terminal_started_attempt_without_receipt_is_uncertain_and_not_retried(self):
        f,authority,request_path,_=self.post_terminal_fixture()
        try:
            f.env["RE7_TEST_FAIL_AFTER_POST_TERMINAL_EXECUTION_AUTHORITY"]="1"
            interrupted=f.resolve_post_terminal_retirement(request_path)
            self.assertNotEqual(interrupted.returncode,0)
            self.assertTrue((f.tx/"post-terminal-retirement-execution.private.json").exists())
            self.assertFalse((authority["receipt"]/"execution-receipt.private.json").exists())
            f.env.pop("RE7_TEST_FAIL_AFTER_POST_TERMINAL_EXECUTION_AUTHORITY")
            denied=f.resolve_post_terminal_retirement(request_path)
            self.assertNotEqual(denied.returncode,0)
            self.assertIn("retirement_execution_outcome_uncertain",denied.stderr)
            self.assertFalse((authority["receipt"]/"execution-receipt.private.json").exists())
            self.assertTrue(f.lock.exists())
        finally:f.close()

    def test_post_terminal_failure_receipt_with_zero_commands_is_denied(self):
        f,authority,request_path,_=self.post_terminal_fixture()
        try:
            f.env["RE7_TEST_FAIL_AFTER_POST_TERMINAL_RECEIPT"]="1"
            interrupted=f.resolve_post_terminal_retirement(request_path)
            self.assertNotEqual(interrupted.returncode,0)
            receipt=authority["receipt"]/"execution-receipt.private.json"
            value=json.loads(receipt.read_text());value["failurePredicate"]="synthetic_failure"
            receipt.write_text(json.dumps(value,sort_keys=True,separators=(",",":"))+"\n")
            review=json.loads(authority["review"].read_text());review["evidenceSha256"]=digest(receipt)
            authority["review"].write_text(json.dumps(review,sort_keys=True,separators=(",",":"))+"\n")
            f.env.pop("RE7_TEST_FAIL_AFTER_POST_TERMINAL_RECEIPT")
            denied=f.resolve_post_terminal_retirement(request_path)
            self.assertNotEqual(denied.returncode,0)
            self.assertIn("retirement_receipt",denied.stderr)
            self.assertTrue(f.lock.exists())
        finally:f.close()

    def test_post_terminal_empty_journal_and_review_binding_are_mandatory(self):
        for divergence in ("journal","review"):
            with self.subTest(divergence=divergence):
                f,authority,request_path,_=self.post_terminal_fixture()
                try:
                    f.env["RE7_TEST_FAIL_AFTER_POST_TERMINAL_RECEIPT"]="1"
                    interrupted=f.resolve_post_terminal_retirement(request_path)
                    self.assertNotEqual(interrupted.returncode,0)
                    if divergence=="journal":
                        (authority["receipt"]/"command-results.private.jsonl").write_text("{}\n")
                    else:
                        review=json.loads(authority["review"].read_text())
                        review["evidenceSha256"]="0"*64
                        authority["review"].write_text(json.dumps(
                            review,sort_keys=True,separators=(",",":"))+"\n")
                    f.env.pop("RE7_TEST_FAIL_AFTER_POST_TERMINAL_RECEIPT")
                    denied=f.resolve_post_terminal_retirement(request_path)
                    self.assertNotEqual(denied.returncode,0)
                    self.assertIn("retirement_"+divergence,denied.stderr)
                    self.assertTrue(f.lock.exists())
                finally:f.close()

    def test_post_terminal_resolution_resumes_after_proven_lock_release(self):
        f,authority,request_path,_=self.post_terminal_fixture()
        try:
            f.env["RE7_TEST_FAIL_AFTER_POST_TERMINAL_LOCK_RELEASE"]="1"
            interrupted=f.resolve_post_terminal_retirement(request_path)
            self.assertNotEqual(interrupted.returncode,0)
            self.assertIn("isolated_failure_after_retirement_lock_release",interrupted.stderr)
            self.assertFalse(f.lock.exists())
            receipt=authority["receipt"]/"execution-receipt.private.json"
            receipt_before=(receipt.read_bytes(),receipt.stat().st_ino,receipt.stat().st_mtime_ns)
            f.env.pop("RE7_TEST_FAIL_AFTER_POST_TERMINAL_LOCK_RELEASE")
            resumed=f.resolve_post_terminal_retirement(request_path)
            self.assertEqual(resumed.returncode,0,(resumed.stdout,resumed.stderr))
            self.assertEqual((receipt.read_bytes(),receipt.stat().st_ino,receipt.stat().st_mtime_ns),receipt_before)
            self.assertTrue((f.tx/"post-terminal-retirement-resolution-receipt.private.json").exists())
        finally:f.close()

    def test_finalize_resume_does_not_repeat_save_restart_or_retirement(self):
        f,r=self.run_case()
        try:
            self.assertEqual(r.returncode,0,(r.stdout,r.stderr))
            f.env["RE7_TEST_FAIL_AFTER_RETENTION"]="1"
            first=f.finalize()
            self.assertNotEqual(first.returncode,0)
            self.assertEqual(f.save_counter.read_text(),"1",(first.stdout,first.stderr))
            self.assertEqual(f.retirement_counter.read_text(),"1")
            f.env.pop("RE7_TEST_FAIL_AFTER_RETENTION")
            second=f.finalize()
            self.assertEqual(second.returncode,0,(second.stdout,second.stderr))
            self.assertEqual(f.save_counter.read_text(),"1")
            self.assertEqual(f.retirement_counter.read_text(),"1")
            self.assertEqual(int(f.counter.read_text()),8)
            self.assertEqual(json.loads((f.tx/"window-state.private.json").read_text())["state"],"DEPLOYED_SANITIZED")
        finally:f.close()


if __name__=="__main__": unittest.main()
