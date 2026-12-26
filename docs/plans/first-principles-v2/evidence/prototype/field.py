#!/usr/bin/env python3
"""Prototipo: ORDER lento e inmutable + pruebas. start | resume | prove | note | close | run | report"""
import sys,os,json,hashlib,subprocess,time,threading,argparse,shlex
from pathlib import Path
def home():
    p=Path.cwd()
    for d in (p,*p.parents):
        if (d/".field").is_dir(): return d/".field"
    sys.exit("no hay campo: field start < encargo")
def lines(h): return {f"L{i}":l.strip() for i,l in enumerate((h/"ORDER.md").read_text().splitlines(),1) if l.strip()}
def sha(h): return hashlib.sha256((h/"ORDER.md").read_bytes()).hexdigest()
def log(h,**k):
    with open(h/"log.jsonl","a") as f: f.write(json.dumps(dict(t=round(time.time(),3),**k),ensure_ascii=False)+"\n")
def state(h):
    s={}
    for l in open(h/"log.jsonl"):
        e=json.loads(l)
        for x in e.get("lines",[]): s[x]=e
    return s
def ids(h,spec):
    L=lines(h);out=[]
    for a in spec.split(","):
        a,b=(a.split("-")+[a])[:2]; out+=[f"L{i}" for i in range(int(a.lstrip("L")),int(b.lstrip("L"))+1) if f"L{i}" in L]
    return out
def intact(h):
    if sha(h)!=(h/"sha").read_text(): sys.exit("ORDER.md cambió: restauralo; el encargo solo lo cambia el usuario")
def show(h):
    intact(h); s=state(h)
    for k,v in lines(h).items():
        e=s.get(k); m="[ ]" if not e else "[n]" if e["k"]=="note" else "[x]" if e["ok"] else "[!]"
        print(m,k,v)
def do(cmd): return subprocess.run(cmd,shell=True,cwd=home().parent,capture_output=True,text=True)
def main():
    p=argparse.ArgumentParser(); q=p.add_subparsers(dest="c",required=True)
    q.add_parser("start");q.add_parser("resume");q.add_parser("close")
    a=q.add_parser("prove");a.add_argument("lines");a.add_argument("cmd")
    a=q.add_parser("note");a.add_argument("lines");a.add_argument("why")
    a=q.add_parser("run");a.add_argument("name");a.add_argument("lines");a.add_argument("check");a.add_argument("task")
    a=q.add_parser("report");a.add_argument("name");a.add_argument("text")
    o=p.parse_args()
    if o.c=="start":
        h=Path(".field"); h.mkdir(); (h/"ORDER.md").write_text(sys.stdin.read()); (h/"sha").write_text(sha(h)); (h/"log.jsonl").touch(); os.chmod(h/"ORDER.md",0o444); show(h); return
    h=home(); intact(h)
    if o.c=="resume": show(h); print(do("git status --short -uall | grep -v .claude/ | head -40").stdout)
    elif o.c=="note": log(h,k="note",lines=ids(h,o.lines),why=o.why,ok=True)
    elif o.c=="prove":
        r=do(o.cmd); log(h,k="proof",lines=ids(h,o.lines),cmd=o.cmd,ok=r.returncode==0); print((r.stdout+r.stderr)[-1500:]); print("probado" if r.returncode==0 else "FALLA",o.lines); sys.exit(r.returncode)
    elif o.c=="close":
        s=state(h); bad=[k for k in lines(h) if k not in s or not s[k]["ok"]]
        for c in dict.fromkeys(e["cmd"] for e in s.values() if e["k"]=="proof"):
            if do(c).returncode: bad.append("falla ahora: "+c)
        if bad: show(h); sys.exit("NO CERRADO: "+", ".join(bad))
        n=[f"{k}: {s[k]['why']}" for k in s if s[k]["k"]=="note"]; log(h,k="closed"); print("CERRADO. Sin prueba ejecutable (decilo al usuario):\n"+"\n".join(n))
    elif o.c=="report": (h/f"{o.name}.report.tmp").write_text(o.text); os.replace(h/f"{o.name}.report.tmp",h/f"{o.name}.report")
    elif o.c=="run": run(h,o)
def run(h,o):
    rep=h/f"{o.name}.report"; rep.unlink(missing_ok=True); me=f"python3 {shlex.quote(os.path.abspath(__file__))}"; t0=time.time()
    L=lines(h); pr=f"{o.task}\n\nReglas (mandan sobre todo lo demás):\n"+"\n".join(L[i] for i in ids(h,o.lines))+f"\n\nVerificá con: {o.check}\nAl terminar, como ÚLTIMA acción, ejecutá: {me} report {o.name} '<qué hiciste, qué falta>'"
    p=subprocess.Popen(["claude","-p","--no-session-persistence","--output-format","stream-json","--verbose","--permission-mode","acceptEdits","--allowedTools",f"Read,Grep,Glob,Edit,Write,Bash({o.check}),Bash({o.check} *),Bash({me} report *)"],cwd=h.parent,stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
    p.stdin.write(pr);p.stdin.close(); last=["iniciando"]; den=[0]
    def rd():
        for l in p.stdout:
            try:j=json.loads(l)
            except ValueError:continue
            if "requires approval" in l: den[0]+=1
            for c in (j.get("message") or {}).get("content") or []:
                if isinstance(c,dict) and c.get("type")=="tool_use":
                    x=c["input"]; last[0]=c["name"]+" "+str(x.get("file_path") or x.get("command") or "").split("/")[-1][:50]; print(f"[{time.time()-t0:5.0f}s] {o.name}: {last[0]}",flush=True)
    threading.Thread(target=rd,daemon=True).start(); beat=time.time()
    while not rep.exists() and p.poll() is None:
        time.sleep(.02)
        if time.time()-beat>15: beat=time.time(); print(f"[{beat-t0:5.0f}s] {o.name}: vivo, último: {last[0]}",flush=True)
    seen=time.time(); ok=rep.exists(); lat=seen-rep.stat().st_mtime if ok else None
    if p.poll() is None: p.terminate()
    r=do(o.check); log(h,k="proof",lines=ids(h,o.lines),cmd=o.check,ok=r.returncode==0)
    print(f"[{time.time()-t0:5.0f}s] {o.name}: {'INFORMÓ' if ok else 'TERMINÓ SIN INFORME'}; aviso {None if lat is None else round(lat*1000)} ms; denegados {den[0]}; verificación {'OK' if r.returncode==0 else 'FALLA'}\n{rep.read_text() if ok else ''}")
main()
