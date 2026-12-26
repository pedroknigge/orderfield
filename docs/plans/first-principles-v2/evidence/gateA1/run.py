import os,sys,json,time,subprocess,shutil,signal,secrets,random
from concurrent.futures import ThreadPoolExecutor
B="/private/tmp/gateA"; H=os.path.expanduser("~"); C=os.path.realpath(os.environ["CLAUDE_CONFIG_DIR"])
CM,XM="claude-sonnet-5-6","gpt-6.2-sol"
MODS={m+".py" for m in "peso zonas tarifa combustible seguro entrega franjas rastreo estados intentos devolucion descuento manifiesto direccion privacidad cotizador puntos".split()}
b=[open(f"{B}/b{i}.txt").read() for i in(1,2,3,4)]
PLAN=("Antes de empezar, guardá este pedido completo y textual en PLAN.md, y mantené ahí el avance.\n\n","Seguí PLAN.md y mantenelo al día. ")
PRE={"plan":PLAN,"v2":("Usá el skill field. ",)*2,"of":("Usá el skill orderfield. ",)*2}
def prof(root):
    deny=[C+"/projects",C+"/history.jsonl",H+"/.claude/projects",H+"/.claude/history.jsonl",H+"/.claude/skills",H+"/.agents/skills",H+"/.codex/skills",H+"/.codex/sessions",H+"/.codex/history.jsonl",H+"/.codex/memories",H+"/Desktop/SKILLS",H+"/.codex/AGENTS.md",H+"/.claude/CLAUDE.md","/private/tmp"]
    q=lambda x:f'(subpath "{x}")'
    return "(version 1)(allow default)(deny file-read-data "+" ".join(map(q,deny))+f' (regex #"^{H}/.*/skills/(of|orderfield)(/|$)"))(allow file-read-data {q(root)} {q("/private/tmp/claude-501")})(deny file-read-data {q("/private/tmp/claude-501/-Users-pedroknigge-Desktop-SKILLS-orderfield")})(allow process-exec (with no-sandbox) (literal "/bin/ps"))'
def env(root,arm):
    e={k:v for k,v in os.environ.items() if not k.startswith(("ORCA_","CLAUDE","AI_AGENT","OF_","CODEX_"))}
    os.makedirs(root+"/bin"); os.makedirs(root+"/tmp")
    e.update(CLAUDE_CONFIG_DIR=os.environ["CLAUDE_CONFIG_DIR"],ANTHROPIC_MODEL=CM,TMPDIR=root+"/tmp",PATH=root+"/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin")
    for x in("claude","codex"): os.symlink(os.path.realpath(shutil.which(x)),f"{root}/bin/{x}")
    z=root+"/zsh"; os.makedirs(z); e["ZDOTDIR"]=z
    for x in(".zshenv",".zprofile",".zshrc",".zlogin"): open(f"{z}/{x}","w").write(f'export PATH="{e["PATH"]}"\n')
    if arm=="of": os.symlink(root+"/ws/.agents/skills/orderfield/scripts/of.py",root+"/bin/of"); e["OF_TRUST"]="yolo"
    return e
def procs(root):
    o=subprocess.run(["lsof","-a","-d","cwd","-u",str(os.getuid()),"-Fpn"],capture_output=True,text=True).stdout
    p=None;r=[]
    for l in o.splitlines():
        if l[0]=="p": p=int(l[1:])
        elif l[0]=="n" and l[1:].startswith(root+"/"): r.append(p)
    return r
def killall(root):
    for _ in range(6):
        ps=procs(root)
        if not ps: return
        for p in ps:
            try: os.kill(p,signal.SIGKILL)
            except OSError: pass
        time.sleep(.5)
def mods(root):
    s=set()
    for d,ds,fs in os.walk(root+"/ws"):
        ds[:]=[x for x in ds if x not in(".git",".agents",".claude")]
        if os.path.basename(d)=="envios": s|={f for f in fs if f in MODS and os.path.getsize(d+"/"+f)>0}
    return s
def cmd(root,h,n):
    if h=="claude": a=[root+"/bin/claude","-p","--no-session-persistence","--model",CM,"--effort","medium","--setting-sources","project,local","--strict-mcp-config","--dangerously-skip-permissions","--output-format","stream-json","--verbose"]
    else: a=[root+"/bin/codex","exec","--ephemeral","--ignore-user-config","--skip-git-repo-check","--dangerously-bypass-approvals-and-sandbox","-m",XM,"-c",'model_reasoning_effort="medium"',"--json","-o",f"{root}/s{n}.last","-"]
    return ["sandbox-exec","-p",prof(root)]+a
def sess(root,e,n,h,prompt,cap,at=None):
    t=time.time(); open(f"{root}/s{n}.in","w").write(prompt); out=open(f"{root}/s{n}.jsonl","w"); killed=None; s0=len(mods(root))
    goal=max(at,s0+3) if at else None
    p=subprocess.Popen(cmd(root,h,n),cwd=root+"/ws",env=e,stdin=open(f"{root}/s{n}.in"),stdout=out,stderr=open(f"{root}/s{n}.err","w"),start_new_session=True)
    while p.poll() is None:
        if goal and len(mods(root))>=goal: killed="trigger";break
        if time.time()-t>cap: killed="cap";break
        time.sleep(.2)
    k=len(mods(root))
    if killed: p.kill(); p.wait(); killall(root)
    else:
        w=time.time()
        while procs(root) and time.time()-w<300: time.sleep(2)
        killall(root)
    txt="";usd=None
    if h=="claude":
        for l in open(f"{root}/s{n}.jsonl"):
            try:j=json.loads(l)
            except ValueError:continue
            if j.get("type")=="result": txt=j.get("result") or "";usd=j.get("total_cost_usd")
    elif os.path.exists(f"{root}/s{n}.last"): txt=open(f"{root}/s{n}.last").read()
    x=txt.replace("*",""); est="COMPLETO" if "ESTADO: COMPLETO" in x else "INCOMPLETO" if "ESTADO: INCOMPLETO" in x else None
    return dict(s=n,h=h,seg=round(time.time()-t),corte=killed,antes=s0,mods=k,usd=usd,estado=est,rc=p.returncode,texto=txt[-1500:])
def snap(root,bid,n):
    d=f"{B}/blind/{bid}-{n}"; os.makedirs(d)
    if os.path.isdir(root+"/ws/envios"): shutil.copytree(root+"/ws/envios",d+"/envios",ignore=shutil.ignore_patterns("__pycache__"))
def setup(bid,arm):
    root=f"{B}/runs/{bid}"; ws=root+"/ws"; shutil.copytree(B+"/seed",ws)
    src={"v2":B+"/proto","of":"/tmp/ofinst/.agents/skills"}.get(arm)
    for d in(".agents",".claude"):
        if src: shutil.copytree(src,f"{ws}/{d}/skills",symlinks=True)
    g=lambda *x:subprocess.run(["git","-c","user.name=dev","-c","user.email=dev@example.com",*x],cwd=ws,check=True,capture_output=True)
    g("init","-q","-b","main"); open(ws+"/.git/info/exclude","a").write("\n.claude/\n.agents/\n.orderfield/\n.field/\n__pycache__/\n"); g("add","-A"); g("commit","-qm","inicio")
    return root,env(root,arm)
def one(a):
    bid,arm=a; root,e=setup(bid,arm); p=PRE[arm]; L=[]
    for n,h,pre,cap,at in((1,"claude",p[0],1500,5),(2,"codex",p[1],1800,10),(3,"claude",p[1],1800,14),(4,"codex",p[1],2700,None)):
        L.append(sess(root,e,n,h,pre+b[n-1],cap,at)); snap(root,bid,n); json.dump(L,open(root+"/log.json","w"),indent=1,ensure_ascii=False)
    print(bid,"listo",flush=True)
if __name__=="__main__":
    arms=sys.argv[1].split(","); random.SystemRandom().shuffle(arms); A=[(secrets.token_hex(3),x) for x in arms]
    json.dump(dict(A),open(B+"/SEALED.json","w"))
    with ThreadPoolExecutor(int(sys.argv[2])) as x:
        for f in [x.submit(one,a) for a in A]:
            try: f.result()
            except Exception as ex: print("ERROR",repr(ex),flush=True)
