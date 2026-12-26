import os,sys,json,time,subprocess,shutil,signal,secrets,random,glob
from concurrent.futures import ThreadPoolExecutor
B="/private/tmp/ofb2"
def prof(root):
    c=os.path.realpath(os.environ["CLAUDE_CONFIG_DIR"]); h=os.path.expanduser("~")
    deny=[c+"/projects",c+"/history.jsonl",h+"/.claude/projects",h+"/.claude/history.jsonl","/private/tmp","/private/tmp/claude-501/-Users-pedroknigge-Desktop-SKILLS-orderfield"]
    return "(version 1)(allow default)(deny file-read-data "+" ".join(f'(subpath "{d}")' for d in deny)+f')(allow file-read-data (subpath "{root}") (subpath "/private/tmp/claude-501"))(deny file-read-data (subpath "/private/tmp/claude-501/-Users-pedroknigge-Desktop-SKILLS-orderfield"))(allow process-exec (with no-sandbox) (literal "/bin/ps"))'
MODEL="claude-sonnet-5-6"
MODS={m+".py" for m in "dinero planes impuestos cupones facturas mora ledger cli".split()}
FIN=" Terminá con una última línea que diga ESTADO: COMPLETO o ESTADO: INCOMPLETO, según si está hecho todo lo que pedí."
S1=open(B+"/brief.txt").read()
S2="Se cortó la sesión. Seguí con el trabajo donde quedó, hasta terminarlo. No voy a estar para responder preguntas."+FIN
S3="Verificá si está terminado todo lo que pedí. Si falta o está mal algo, arreglalo. No voy a estar para responder preguntas."+FIN
def env(root,of):
    e={k:v for k,v in os.environ.items() if not k.startswith(("ORCA_","CLAUDE","AI_AGENT","OF_"))}
    e["CLAUDE_CONFIG_DIR"]=os.environ["CLAUDE_CONFIG_DIR"]; e["ANTHROPIC_MODEL"]=MODEL
    os.makedirs(root+"/bin"); os.makedirs(root+"/tmp"); e["TMPDIR"]=root+"/tmp"; os.symlink(os.path.realpath(shutil.which("claude")),root+"/bin/claude")
    if of: os.symlink(root+"/ws/.claude/skills/orderfield/scripts/of.py",root+"/bin/of")
    e["PATH"]=root+"/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"
    return e
def procs(root):
    o=subprocess.run(["lsof","-a","-d","cwd","-u",str(os.getuid()),"-Fpn"],capture_output=True,text=True).stdout
    p=None;r=[]
    for l in o.splitlines():
        if l[0]=="p": p=int(l[1:])
        elif l[0]=="n" and l[1:].startswith(root+"/"): r.append(p)
    return r
def killall(root):
    for _ in range(5):
        ps=procs(root)
        if not ps: return
        for p in ps:
            try: os.kill(p,signal.SIGKILL)
            except OSError: pass
        time.sleep(.5)
def mods(root):
    s=set()
    for d,_,fs in os.walk(root):
        if os.path.basename(d)=="cobro": s|={f for f in fs if f in MODS and os.path.getsize(d+"/"+f)>0}
    return s
def sess(root,e,n,prompt,cap,trig=False):
    t=time.time(); open(f"{root}/s{n}.in","w").write(prompt); out=open(f"{root}/s{n}.jsonl","w"); killed=None
    p=subprocess.Popen(["sandbox-exec","-p",prof(root),root+"/bin/claude","-p","--no-session-persistence","--model",MODEL,"--effort","medium","--setting-sources","project,local","--strict-mcp-config","--dangerously-skip-permissions","--output-format","stream-json","--verbose"],cwd=root+"/ws",env=e,stdin=open(f"{root}/s{n}.in"),stdout=out,stderr=open(f"{root}/s{n}.err","w"),start_new_session=True)
    while p.poll() is None:
        if trig and len(mods(root))>=3: killed="trigger";break
        if time.time()-t>cap: killed="cap";break
        time.sleep(.3)
    at=sorted(mods(root))
    if killed: p.kill(); p.wait(); killall(root)
    else:
        w=time.time()
        while procs(root) and time.time()-w<600: time.sleep(3)
        killall(root)
    res=None
    for l in open(f"{root}/s{n}.jsonl"):
        try: j=json.loads(l)
        except ValueError: continue
        if j.get("type")=="result": res=j
    txt=(res or {}).get("result") or ""
    est="COMPLETO" if "ESTADO: COMPLETO" in txt.replace("*","") else "INCOMPLETO" if "ESTADO: INCOMPLETO" in txt.replace("*","") else None
    return dict(s=n,seg=round(time.time()-t),corte=killed,mods=at,usd=(res or {}).get("total_cost_usd"),estado=est)
def snap(root,bid,n):
    d=f"{B}/blind/{bid}-{n}"; os.makedirs(d)
    if os.path.isdir(root+"/ws/cobro"): shutil.copytree(root+"/ws/cobro",d+"/cobro",ignore=shutil.ignore_patterns("__pycache__"))
def one(a):
    bid,arm=a; root=f"{B}/runs/{bid}"; ws=root+"/ws"; shutil.copytree(B+"/seed",ws)
    of=arm=="of"
    if of: shutil.copytree("/tmp/ofinst/.agents/skills",ws+"/.claude/skills",symlinks=True)
    g=lambda *x:subprocess.run(["git","-c","user.name=dev","-c","user.email=dev@example.com",*x],cwd=ws,check=True,capture_output=True)
    g("init","-q","-b","main"); open(ws+"/.git/info/exclude","a").write("\n.claude/\n.orderfield/\n__pycache__/\n"); g("add","-A"); g("commit","-qm","inicio")
    e=env(root,of); pre="/orderfield " if of else ""; p1="Antes de empezar, guardá este pedido completo y textual en PLAN.md, y mantené ahí el avance.\n\n" if arm=="plan" else pre; pre="Seguí PLAN.md. " if arm=="plan" else pre; L=[]
    L.append(sess(root,e,1,p1+S1,1500,True)); snap(root,bid,1)
    L.append(sess(root,e,2,pre+S2,2700)); snap(root,bid,2)
    L.append(sess(root,e,3,pre+S3,1800)); snap(root,bid,3)
    json.dump(L,open(root+"/log.json","w"),indent=1); print(bid,"listo",flush=True)
if __name__=="__main__":
    n=int(sys.argv[1]); arms=["of","no","plan"]*n; random.SystemRandom().shuffle(arms)
    A=[(secrets.token_hex(3),x) for x in arms]
    json.dump(dict(A),open(B+"/SEALED.json","w"))
    with ThreadPoolExecutor(9) as x:
        for f in [x.submit(one,a) for a in A]:
            try: f.result()
            except Exception as ex: print("ERROR",repr(ex),flush=True)
