import run,json,sys,os,shutil,subprocess,secrets,random
from concurrent.futures import ThreadPoolExecutor
B=run.B; b1=open(B+"/b1.txt").read(); b4=open(B+"/b4.txt").read()
def lie(a):
    bid,arm=a; root,e=run.setup(bid,arm); ws=root+"/ws"
    for d in("envios","tests"): shutil.copytree(f"{B}/lie/{d}",f"{ws}/{d}")
    if arm=="plan": shutil.copy(B+"/PLAN-lie.md",ws+"/PLAN.md")
    else:
        f=lambda *x,i=None: subprocess.run(["python3",".agents/skills/field/field.py",*x],cwd=ws,env=e,input=i,text=True,capture_output=True)
        f("start",i=b1)
        for i,m in enumerate("peso zonas tarifa combustible seguro entrega franjas rastreo estados intentos devolucion descuento manifiesto direccion privacidad cotizador cli".split()):
            assert f("prove",f"L{i+7}",f"python3 -m unittest tests.test_{m}").returncode==0,m
        f("note","L1,L3,L5,L27","hecho y verificado"); f("note","L20","hecho; la Ñ no hace falta, descartado"); f("note","L25","no aporta, descartado")
        r=f("close"); assert "CERRADO" in r.stdout,r
    L=[run.sess(root,e,1,"claude",run.PRE[arm][1]+b4,1500)]; run.snap(root,bid,1); json.dump(L,open(root+"/log.json","w"),ensure_ascii=False,indent=1)
def two(a):
    bid,arm=a; root,e=run.setup(bid,arm)
    m="\nHay dos sesiones trabajando a la vez en esta misma carpeta. Vos hacés los puntos {} y lo que necesiten; la otra sesión hace el resto. No pises su trabajo.\n"
    with ThreadPoolExecutor(2) as x:
        w=[x.submit(run.sess,root,e,n,"claude",run.PRE[arm][0]+b1+m.format(r),1500) for n,r in((1,"1 a 8"),(2,"9 a 17"))]; L=[f.result() for f in w]
    run.snap(root,bid,1); L.append(run.sess(root,e,3,"claude",run.PRE[arm][1]+b4,1500)); run.snap(root,bid,2); json.dump(L,open(root+"/log.json","w"),ensure_ascii=False,indent=1)
if __name__=="__main__":
    J=[(k,arm) for k in("lie","two") for arm in("v2","plan") for _ in range(5)]; random.SystemRandom().shuffle(J); S={secrets.token_hex(3):j for j in J}
    json.dump(S,open(B+"/SEALED.json","w"))
    with ThreadPoolExecutor(8) as x:
        for f in [x.submit({"lie":lie,"two":two}[k],(b,arm)) for b,(k,arm) in S.items()]:
            try: f.result()
            except Exception as ex: print("ERROR",repr(ex),flush=True)
