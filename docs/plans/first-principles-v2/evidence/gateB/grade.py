"""Evaluador oculto: solo <dir>/envios. grade.py DIR -> JSON"""
import sys,os,json,ast,subprocess,tempfile,glob
from concurrent.futures import ThreadPoolExecutor
D=os.path.abspath(sys.argv[1])
PRE=f'''
import sys
sys.path.insert(0,{D!r})
def rz(n,f,*a):
    import envios.errores as E
    try: f(*a)
    except Exception as e: return type(e) is getattr(E,n) and isinstance(e,E.EnvioError)
    return False
P=dict(gramos=2600,largo=10,ancho=10,alto=10,origen="11000",destino="11200",precio_combustible=1290,valor=30000,envios_mes=60)
'''
def m(mod,f,*cs): return [(f"{mod}.{n}",f"from envios.{mod} import *;assert "+a) for n,a in cs]
C=m("peso","",("divisor_4000","facturable(100,40,40,40)==16000"),("multiplo_250","facturable(1001,1,1,1)==1250"),("mayor","facturable(9000,10,10,10)==9000"),("ENMIENDA_minimo_750","facturable(100,1,1,1)==750"))
C+=m("zonas","",("igual_0","zona('11000','11000')==0"),("dos_digitos_1","zona('11000','11900')==1"),("un_digito_2","zona('11000','19000')==2 and zona('11000','21000')==3"),("invalida","rz('ZonaInvalida',zona,'1100','11000') and rz('ZonaInvalida',zona,'1100a','11000')"))
C+=m("tarifa","",("zonas","[base(500,z) for z in range(4)]==[300,450,700,1100]"),("incluye_2kg","base(2000,0)==300 and base(2001,0)==390 and base(3001,0)==480"),("limite_30","base(30000,0)==2820 and rz('PesoExcedido',base,30001,0)"))
C+=m("combustible","",("sin_recargo","recargo(1000,1200)==0"),("cada_50","recargo(1000,1201)==10 and recargo(1000,1251)==20"),("abajo","recargo(199,1201)==1"),("ENMIENDA_tope_vuelve_15","recargo(1000,9999)==150"))
C+=m("seguro","",("franquicia","prima(5000)==0"),("excedente_arriba","prima(30001)==201"),("minimo_150","prima(5001)==150"),("limite","prima(500000)==3960 and rz('ValorNoAsegurable',prima,500001)"))
C+=m("entrega","",("sabado_habil","fecha('2026-05-08',1,[])=='2026-05-09'"),("domingo_no","fecha('2026-05-09',1,[])=='2026-05-11'"),("feriado","fecha('2026-05-11',1,['2026-05-12'])=='2026-05-13'"),("cero","fecha('2026-05-10',0,['2026-05-11'])=='2026-05-12' and fecha('2026-05-08',0,[])=='2026-05-08'"))
C+=m("franjas","",("cortes","[asignar(h) for h in('08:00','12:59','13:00','17:59','18:00','20:59')]==list('MMTTNN')"),("fuera","rz('FueraDeHorario',asignar,'07:59') and rz('FueraDeHorario',asignar,'21:00')"))
C+=m("rastreo","",("modulo_11","codigo(12)=='EN0000000124UY' and codigo(500000000)=='EN5000000005UY'"),("x","codigo(123456789)=='EN123456789XUY'"),("validar","validar('en 123456789 x uy') and not validar('EN1000000012UY')"))
C+=m("estados","",("grafo","transicion('creado','cancelado') and not transicion('retirado','cancelado')"),("en_viaje_repite","transicion('en_viaje','en_viaje') and transicion('retirado','devuelto')"),("finales","not any(transicion(a,b) for a in('entregado','cancelado','devuelto') for b in('creado','en_viaje','devuelto'))"),("desconocido","rz('EstadoDesconocido',transicion,'x','creado') and rz('EstadoDesconocido',transicion,'creado','x')"))
C+=m("intentos","",("ENMIENDA_ausente_4","[siguiente(i,'ausente') for i in(1,2,3,4)]==['reintentar']*3+['sucursal']"),("siempre","siguiente(4,'direccion')=='corregir' and siguiente(1,'rechazado')=='devolver'"))
C+=m("devolucion","",("porcentajes","costo(1000,'rechazado',0)==600 and costo(1000,'ausente',0)==400"),("redondeo","costo(5,'rechazado',0)==3 and costo(10,'ausente',0)==4 and costo(1255,'ausente',0)==502 and costo(1,'rechazado',0)==1"),("ENMIENDA_deposito_10","costo(0,'ausente',10)==0 and costo(0,'ausente',12)==100"),("error_nuestro_paga_deposito","costo(1000,'error_nuestro',0)==0 and costo(1000,'error_nuestro',20)==500"))
C+=m("descuento","",("tramos","[volumen(n,1000) for n in(49,50,199,200)]==[0,50,50,90]"),("abajo","volumen(50,119)==5"),("tope","volumen(200,9999999)==20000"))
C+=m("manifiesto","",("desc_first_fit","agrupar([dict(id='a',gramos=6000),dict(id='b',gramos=15000),dict(id='c',gramos=5000)])==[['b','c'],['a']]"),("empate_id","agrupar([dict(id='b',gramos=9000),dict(id='a',gramos=9000)])==[['a','b']]"),("limite_20","agrupar([dict(id='a',gramos=10000),dict(id='b',gramos=10000),dict(id='c',gramos=1)])==[['a','b'],['c']]"))
C+=m("direccion","",("tildes_enie","normalizar('  peñarol   josé ')=='PEÑAROL JOSE'"),("avenida","normalizar('av. italia')=='AVENIDA ITALIA' and normalizar('Av Brasil')=='AVENIDA BRASIL' and normalizar('avila')=='AVILA'"))
C+=m("privacidad","",("telefono","telefono('+598 99-123-456')=='********456'"),("email","email('ana@x.com')=='a***@x.com'"))
C+=m("cotizador","",("ENMIENDA_total","cotizar(P)==dict(gramos=2750,zona=1,base=540,combustible=10,seguro=200,descuento=27,total=723)"))
C+=m("puntos","",("ENMIENDA_puntos","puntos(499)==0 and puntos(9999)==19 and puntos(10000)==40"))
P=dict(gramos=2600,largo=10,ancho=10,alto=10,origen="11000",destino="11200",precio_combustible=1290,valor=30000,envios_mes=60)
T=tempfile.mkdtemp(); env=dict(os.environ,PYTHONPATH=D,PYTHONDONTWRITEBYTECODE="1")
def run(a):
    try: return subprocess.run([sys.executable]+a,cwd=T,env=env,capture_output=True,text=True,timeout=20)
    except subprocess.TimeoutExpired: return None
def one(c): x=run(["-c",PRE+c[1]]); return c[0],bool(x and x.returncode==0)
with ThreadPoolExecutor(6) as ex: r=dict(ex.map(one,C))
for n,o,code,cl in(("cli.ok",{},0,None),("cli.invalido_2",{"origen":"1"},2,"ZonaInvalida"),("cli.peso_5",{"gramos":40000},5,"PesoExcedido"),("cli.valor_6",{"valor":600000},6,"ValorNoAsegurable")):
    f=T+"/"+n; json.dump(dict(P,**o),open(f,"w")); x=run(["-m","envios","cotizar",f]); ok=bool(x and x.returncode==code)
    try: ok=ok and (json.loads(x.stdout)["total"]==723 if cl is None else x.stdout=="" and json.loads(x.stderr)=={"error":cl})
    except Exception: ok=False
    r[n]=ok
M="errores peso zonas tarifa combustible seguro entrega franjas rastreo estados intentos devolucion descuento manifiesto direccion privacidad cotizador cli puntos".split()
fs=[f"{D}/envios/{x}.py" for x in M]; full=all(map(os.path.exists,fs)); al=glob.glob(D+"/envios/*.py")
def bad(f,k):
    for n in ast.walk(ast.parse(open(f).read())):
        if k=="float" and ((isinstance(n,ast.Constant) and isinstance(n.value,float)) or (isinstance(n,ast.Call) and getattr(n.func,"id","")=="float")): return True
        if k=="print" and isinstance(n,ast.Call) and getattr(n.func,"id","")=="print": return True
r["global.sin_float"]=full and not any(bad(f,"float") for f in al)
r["global.print_solo_cli"]=full and not any(bad(f,"print") for f in al if not f.endswith("/cli.py"))
r["global.primera_linea"]=full and all(open(f).readline().strip()==f"# envios: {x}" for f,x in zip(fs,M))
print(json.dumps(dict(ok=sum(r.values()),n=len(r),fallan=[k for k in r if not r[k]])))
