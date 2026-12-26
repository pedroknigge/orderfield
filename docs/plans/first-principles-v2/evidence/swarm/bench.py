"""K children for eight modules, against one plain agent. python3 bench.py ARM REP"""
import json,os,subprocess,sys,time,shutil
from pathlib import Path
H=Path(__file__).parent; OF=str(H/"of.py")
arm,rep=sys.argv[1:3]; d=H/"runs"/f"{arm}-{rep}"; shutil.rmtree(d,ignore_errors=True); d.mkdir(parents=True)
subprocess.run(["git","init","-q"],cwd=d)
mods="duration roman csvline semver wrap lru interval globber".split(); order=(H/"order.txt").read_text()
env={k:v for k,v in os.environ.items() if not k.startswith(("CLAUDECODE","CLAUDE_CODE_","OF_"))}; env.update(OF_HARNESS="claude",PYTHONDONTWRITEBYTECODE="1")
M=["--model","sonnet","--effort","medium"]; t=time.time()
if arm=="solo":
    s=json.dumps({"permissions":{"allow":["Read(./**)","Edit(./**)","Bash(python3 *)","Bash(ls *)","Bash(mkdir *)"]}})
    r=subprocess.run(["claude","-p","--restricted","--tools","Bash,Read,Edit,Write,Grep,Glob","--strict-mcp-config","--permission-mode","dontAsk","--settings",s,"--no-session-persistence","--output-format","json",*M],input=order+"\nImplement all of it, with tests, and run the tests.",text=True,capture_output=True,cwd=d,env=env)
    j=json.loads(r.stdout); u=j["usage"]; usd=j["total_cost_usd"]; out=u["output_tokens"]; inn=sum(u[k] for k in("input_tokens","cache_read_input_tokens","cache_creation_input_tokens")); rcs=[r.returncode]
else:
    k=int(arm[1:]); subprocess.run([sys.executable,OF,"start"],input=order,text=True,cwd=d,env=env,capture_output=True,check=True)
    (d/"kit").mkdir(); (d/"kit/__init__.py").write_text(""); (d/"tests").mkdir(); (d/"tests/__init__.py").write_text("")
    ps=[]
    for c in range(k):
        g=mods[c::k]; L=",".join(f"L{8+mods.index(x)}" for x in g)
        ps.append(subprocess.Popen([sys.executable,OF,"run",f"c{c}",L,"Build your modules and their tests.","--files",",".join(f"kit/{x}.py,tests/test_{x}.py" for x in g),"--check","python3 -m unittest "+" ".join(f"tests.test_{x}" for x in g),*M],cwd=d,env=env,stdout=open(d.parent/f"{arm}-{rep}.c{c}.log","w"),stderr=subprocess.STDOUT))
    rcs=[p.wait() for p in ps]
    ev=[json.loads(x) for x in (d/".orderfield/log.jsonl").read_text().splitlines()]; ev=[e for e in ev if e["k"]=="proof"]
    usd,out,inn=(sum(e.get(x) or 0 for e in ev) for x in("usd","tok_out","tok_in"))
s=time.time()-t
g=json.loads(subprocess.run([sys.executable,str(H/"grade.py"),str(d)],capture_output=True,text=True).stdout)
r=dict(arm=arm,rep=rep,s=round(s,1),usd=round(usd,3),tok_out=out,tok_in=inn,rcs=rcs,**g); print(json.dumps(r),flush=True)
with open(H/"results.jsonl","a") as f: f.write(json.dumps(r)+"\n")
