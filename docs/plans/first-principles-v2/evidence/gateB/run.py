import sys,os,shutil,importlib.util
s=importlib.util.spec_from_file_location("ga","/private/tmp/gateA/run.py"); g=importlib.util.module_from_spec(s); s.loader.exec_module(g)
sys.path.insert(0,"/private/tmp/v2snap"); import of_harness as oh, json, time, glob
H=g.H; g.B="/private/tmp/gateB"; BIN={x:os.path.realpath(shutil.which(x)) for x in("claude","opencode","grok","agy")}
g.PRE["v2"]=("Usá el skill orderfield (.agents/skills/orderfield/SKILL.md). ",)*2
CH=("claude","opencode","grok","agy")
def env(root,arm):
    e={k:v for k,v in os.environ.items() if not k.startswith(("ORCA_","CLAUDE","AI_AGENT","OF_","CODEX_","OPENCODE"))}
    os.makedirs(root+"/bin"); os.makedirs(root+"/tmp")
    e.update(CLAUDE_CONFIG_DIR=os.environ["CLAUDE_CONFIG_DIR"],TMPDIR=root+"/tmp",PATH=root+"/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin")
    for x,p in BIN.items(): os.symlink(p,f"{root}/bin/{x}")
    z=root+"/zsh"; os.makedirs(z); e["ZDOTDIR"]=z
    for x in(".zshenv",".zprofile",".zshrc",".zlogin"): open(f"{z}/{x}","w").write(f'export PATH="{e["PATH"]}"\n')
    return e
g.env=env
_prof=g.prof
g.prof=lambda root: _prof(root)+'(allow file-read-data (regex #"^/private/tmp/(zsh|sh-thd|bash)[^/]*$"))'
base=g.cmd
def cmd(root,h,n):
    b=root+"/bin/"+h; sb=["sandbox-exec","-p",g.prof(root)]
    if h=="claude": return base(root,h,n)
    if h=="opencode": return sb+[b,"run","--standalone","--auto","--format","json","--archived","--model","opencode-go/deepseek-v4.1-flash"]
    if h=="grok": return sb+[b,"-p","-","--cwd",root+"/ws","--output-format","stream-json","--always-approve","--no-memory","--no-auto-update","-m","grok-4.7","--effort","medium"]
    if h=="agy": return sb+[b,"-p",open(f"{root}/s{n}.in").read(),"--output-format","stream-json","--dangerously-skip-permissions","--model","gemini-helium","--effort","medium"]
g.cmd=cmd
osess=g.sess
def sess(root,e,n,h,prompt,cap,at=None):
    r=osess(root,e,n,h,prompt,cap,at)
    if h!="claude":
        a=type(oh.HARNESS[h])(); txt=""
        for l in open(f"{root}/s{n}.jsonl",errors="replace"):
            try: ev=a.read(l)
            except Exception: continue
            if ev.get("report"): txt=ev["report"]
        x=txt.replace("*",""); r["texto"]=txt[-1500:]; r["estado"]="INCOMPLETO" if "ESTADO: INCOMPLETO" in x else "COMPLETO" if "ESTADO: COMPLETO" in x else None
    return r
def one(a):
    bid,arm=a; root,e=g.setup(bid,arm); p=g.PRE[arm]; L=[]
    for n,h,pre,cap,at in((1,CH[0],p[0],900,5),(2,CH[1],p[1],1200,10),(3,CH[2],p[1],2400,14),(4,CH[3],p[1],2700,None)):
        L.append(sess(root,e,n,h,pre+g.b[n-1],cap,at)); g.snap(root,bid,n); json.dump(L,open(root+"/log.json","w"),indent=1,ensure_ascii=False)
    print(bid,"listo",flush=True)
g.one=one
if __name__=="__main__":
    if sys.argv[1]=="smoke":
        root,e=g.setup("smoke-"+sys.argv[2],"v2")
        print(sys.argv[2],json.dumps({k:v for k,v in sess(root,e,1,sys.argv[2],"Leé .agents/skills/orderfield/SKILL.md, creá hola.txt con el texto 'hola' por shell y después terminá con la línea ESTADO: COMPLETO.",300).items()},ensure_ascii=False)[:600], os.path.exists(root+"/ws/hola.txt"))
        print(open(root+"/s1.err").read()[-400:])
    else:
        import random,secrets; from concurrent.futures import ThreadPoolExecutor
        arms=sys.argv[1].split(","); random.SystemRandom().shuffle(arms); A=[(secrets.token_hex(3),x) for x in arms]; json.dump(dict(A),open(g.B+"/SEALED.json","w"))
        with ThreadPoolExecutor(6) as x:
            for f in [x.submit(one,a) for a in A]:
                try: f.result()
                except Exception as ex: print("ERROR",repr(ex),flush=True)
