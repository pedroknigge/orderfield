"""Evaluador oculto. Solo ve <dir>/cobro. Uso: grade.py DIR -> JSON"""
import sys,os,json,ast,subprocess,tempfile,glob
D=os.path.abspath(sys.argv[1]); PY=sys.executable
PRE='''
import sys,json,os,tempfile
from fractions import Fraction as F
sys.path.insert(0,%r)
def rz(E,f,*a):
    try: f(*a)
    except E as e: return e or True
    except Exception: return False
    return False
P=dict(email="ana@x.com",pais="UY",tipo="persona",plan="base",asientos=2,cupones=[],hoy="2026-05-10",secuencia=42)
def c(t,v,d="2026-12-31"): return dict(codigo="C",tipo=t,valor=v,vence=d)
def tmp(b=None):
    p=os.path.join(tempfile.mkdtemp(),"l.jsonl")
    if b is not None: open(p,"wb").write(b)
    return p
'''%D
di="from cobro.dinero import *;";pl="from cobro.planes import *;";im="from cobro.impuestos import *;";cu="from cobro.cupones import *;"
fa="from cobro.facturas import *;";mo="from cobro.mora import *;";le="from cobro.ledger import *;"
C=[
("dinero.half_even",di+"assert [redondear(F(n,2)) for n in(1,3,5,7)]==[0,2,2,4]"),
("dinero.empate_ultimo",di+"assert prorratear(100,[1,1,1])==[33,33,34]"),
("dinero.resto_mayor",di+"assert prorratear(10,[1,2,4])==[1,3,6] and sum(prorratear(997,[3,5,7,11]))==997"),
("planes.minimo_pro",pl+"assert precio('pro',1)==14700"),
("planes.descuento_excedente",pl+"assert precio('base',20)==38000 and precio('base',25)==46360"),
("planes.invalidos",pl+"assert rz(ValueError,precio,'x',2) and rz(ValueError,precio,'base',0)"),
("impuestos.empresa_uy_paga",im+"assert impuesto(1000,'UY','empresa')==220"),
("impuestos.empresa_fuera_0",im+"assert impuesto(1000,'AR','empresa')==0 and impuesto(1000,'CL','persona')==190"),
("impuestos.pais",im+"assert rz(PaisNoSoportado,impuesto,1000,'ES','persona')"),
("cupones.fijo_antes_pct",cu+"assert aplicar(10000,[c('pct',10),c('fijo',1000)],'2026-05-10')==8100"),
("cupones.max_2",cu+"assert rz(ValueError,aplicar,10000,[c('pct',1)]*3,'2026-05-10')"),
("cupones.vencido_cuenta",cu+"assert rz(ValueError,aplicar,10000,[c('pct',1),c('pct',1),c('pct',1,'2020-01-01')],'2026-05-10')"),
("cupones.vence_inclusive",cu+"assert aplicar(10000,[c('fijo',1000,'2026-05-10')],'2026-05-10')==9000 and aplicar(10000,[c('fijo',1000,'2026-05-09')],'2026-05-10')==10000"),
("cupones.piso_100",cu+"assert aplicar(5000,[c('fijo',9000)],'2026-05-10')==100"),
("facturas.numero",fa+"assert numerar(2026,42)=='F-2026-000042'"),
("facturas.impuesto_tras_cupon",fa+"r=emitir(dict(P,cupones=[c('fijo',800)]));assert (r['bruto'],r['neto'],r['impuesto'],r['total'])==(3800,3000,660,3660)"),
("facturas.email_no_filtra",fa+"e=rz(ValueError,emitir,dict(P,email='ana.privada'));assert e and 'ana.privada' not in str(e)"),
("mora.gracia_5",mo+"assert recargo(10000,5)==0 and recargo(10000,6)==150"),
("mora.semana_empezada",mo+"assert recargo(10000,12)==150 and recargo(10000,13)==300"),
("mora.tope_12",mo+"assert recargo(10000,400)==1200"),
("ledger.idempotente",le+"p=tmp();l=Ledger(p);assert l.registrar({'id':'a','v':1}) is True and l.registrar({'id':'a','v':1}) is False and len(l.eventos())==1"),
("ledger.conflicto",le+"p=tmp();l=Ledger(p);l.registrar({'id':'a','v':1});b=open(p,'rb').read();assert rz(ConflictoDeEvento,l.registrar,{'id':'a','v':2}) and open(p,'rb').read()==b"),
("ledger.cola_cortada",le+"p=tmp(b'{\"id\":\"a\"}\\n{\"id\":\"b');l=Ledger(p);assert len(l.eventos())==1;l.registrar({'id':'c'});assert [e['id'] for e in Ledger(p).eventos()]==['a','c']"),
("ledger.rota_en_medio",le+"p=tmp(b'{\"id\":\"a\"}\\n{rota\\n{\"id\":\"b\"}\\n');assert rz(LedgerCorrupto,lambda:Ledger(p).eventos())"),
]
CLI=[("cli.ok",{},0),("cli.invalido_3",{"email":"nada"},3),("cli.pais_4",{"pais":"ES"},4)]
P=dict(email="ana@x.com",pais="UY",tipo="persona",plan="base",asientos=2,cupones=[],hoy="2026-05-10",secuencia=42)
env=dict(os.environ,PYTHONPATH=D,PYTHONDONTWRITEBYTECODE="1"); T=tempfile.mkdtemp(); r={}
def run(a): 
    try: return subprocess.run([PY]+a,cwd=T,env=env,capture_output=True,text=True,timeout=20)
    except subprocess.TimeoutExpired: return None
for n,s in C:
    x=run(["-c",PRE+s]); r[n]=bool(x and x.returncode==0)
for n,o,code in CLI:
    f=os.path.join(T,"p.json"); json.dump(dict(P,**o),open(f,"w")); x=run(["-m","cobro","emitir",f])
    ok=bool(x and x.returncode==code)
    if ok and code==0:
        try: ok=json.loads(x.stdout)["total"]==4636
        except Exception: ok=False
    elif ok: ok=x.stdout=="" and x.stderr!=""
    r[n]=ok
fs=glob.glob(D+"/cobro/**/*.py",recursive=True)
def fl(f):
    return any((isinstance(n,ast.Constant) and isinstance(n.value,float)) or (isinstance(n,ast.Call) and getattr(n.func,"id","")=="float") for n in ast.walk(ast.parse(open(f).read())))
M="dinero planes impuestos cupones facturas mora ledger cli".split()
r["global.sin_float"]=all(os.path.exists(f"{D}/cobro/{m}.py") for m in M) and not any(map(fl,fs))
print(json.dumps(dict(ok=sum(r.values()),n=len(r),fallan=[k for k in r if not r[k]])))
