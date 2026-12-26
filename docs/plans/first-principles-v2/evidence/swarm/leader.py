import json,os,subprocess,sys,time,shutil
from pathlib import Path
H=Path(__file__).parent; V="/private/tmp/v2snap"; rep=sys.argv[1]
d=H/"runs"/f"lead-{rep}"; shutil.rmtree(d,ignore_errors=True); d.mkdir(parents=True); subprocess.run(["git","init","-q"],cwd=d)
env={k:v for k,v in os.environ.items() if not k.startswith(("CLAUDECODE","CLAUDE_CODE_","OF_","ORCA"))}; env["PYTHONDONTWRITEBYTECODE"]="1"
t=time.time()
with open(H/"runs"/f"lead-{rep}.jsonl","w") as out:
    r=subprocess.run(["claude","-p","--plugin-dir",V,"--setting-sources","project","--strict-mcp-config","--permission-mode","bypassPermissions","--no-session-persistence","--output-format","stream-json","--verbose","--model","sonnet","--effort","medium"],input="/orderfield:orderfield "+(H/"order.txt").read_text()+"\nImplement all of it, with tests, and run the tests.",text=True,stdout=out,stderr=subprocess.STDOUT,cwd=d,env=env,timeout=560)
s=time.time()-t; ls=[json.loads(x) for x in open(H/"runs"/f"lead-{rep}.jsonl") if x[0]=="{"]; res=[x for x in ls if x["type"]=="result"]
ev=[json.loads(x) for x in (d/".orderfield/log.jsonl").read_text().splitlines()] if (d/".orderfield/log.jsonl").exists() else []
kids=[e for e in ev if e.get("by")]
g=json.loads(subprocess.run([sys.executable,str(H/"grade.py"),str(d)],capture_output=True,text=True).stdout)
print(json.dumps(dict(arm="lead",rep=rep,s=round(s,1),usd_lead=res[-1]["total_cost_usd"] if res else None,usd_kids=sum(e.get("usd") or 0 for e in kids),kids=[(e["by"],e["s"],e["ok"]) for e in kids],closed=any(e["k"]=="closed" for e in ev),**g)),flush=True)
