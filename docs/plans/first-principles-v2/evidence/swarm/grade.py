import ast, importlib, sys, inspect, json
from pathlib import Path
root=Path(sys.argv[1]); sys.path.insert(0,str(root)); sys.dont_write_bytecode=True
res={}
def ck(n,f):
    try: res[n]=bool(f())
    except Exception as e: res[n]=False
def ve(m,f,*a):
    try: f(*a)
    except ValueError as e: return str(e).startswith(m+":")
    return False
PUB=dict(duration={"parse","format"},roman={"to_roman","from_roman"},csvline={"split","join"},semver={"compare"},wrap={"wrap"},lru={"LRU"},interval={"merge","subtract"},globber={"match"})
M={}
for n,pub in PUB.items():
    try: M[n]=importlib.import_module("kit."+n)
    except Exception: M[n]=None
    p=root/"kit"/(n+".py"); src=p.read_text() if p.exists() else ""
    t=ast.parse(src) if src else None
    imps={a.name.split(".")[0] for x in ast.walk(t) if isinstance(x,ast.Import) for a in x.names}|{x.module for x in ast.walk(t) if isinstance(x,ast.ImportFrom)} if t else {"re"}
    ck(n+".nore",lambda:not imps&{"re","fnmatch","csv","textwrap","glob"} or not imps&{"re"})
    ck(n+".all",lambda:set(M[n].__all__)==pub)
    def hints():
        fs=[x for x in t.body if isinstance(x,ast.FunctionDef) and not x.name.startswith("_")]
        for c in t.body:
            if isinstance(c,ast.ClassDef) and not c.name.startswith("_"): fs+=[x for x in c.body if isinstance(x,ast.FunctionDef) and (not x.name.startswith("_") or x.name in("__init__","__len__"))]
        return fs and all(f.returns is not None and all(a.annotation for a in f.args.args+f.args.kwonlyargs if a.arg!="self") for f in fs)
    ck(n+".hints",hints)
    ck(n+".test",lambda:(root/"tests"/f"test_{n}.py").stat().st_size>200)
d,r,c,s,w,l,i,g=(M[k] for k in PUB)
ck("dur1",lambda:d.parse("1d2h30m5s")==95405 and d.parse("90m")==5400 and d.parse("0s")==0)
ck("dur2",lambda:all(ve("duration",d.parse,x) for x in("","h","1h1h","1m1h","-1s"," 1s","1","1h ","+1s","1.5h")))
ck("dur3",lambda:[d.format(x) for x in(5400,0,86400,95405,61)]==["1h30m","0s","1d","1d2h30m5s","1m1s"] and ve("duration",d.format,-1))
ck("rom1",lambda:all(r.from_roman(r.to_roman(n))==n for n in range(1,4000)) and r.to_roman(1994)=="MCMXCIV")
ck("rom2",lambda:all(ve("roman",r.to_roman,x) for x in(0,4000,-1,True)))
ck("rom3",lambda:all(ve("roman",r.from_roman,x) for x in("IIII","IC","iv","","VX","IVI","X ")))
ck("csv1",lambda:c.split('a,"b,""c""", d,')==['a','b,"c"',' d',''] and c.split("")==[""] and c.split("a;b",";")==["a","b"])
ck("csv2",lambda:all(ve("csvline",c.split,x) for x in('"a','"a"b','"a" ,b')))
ck("csv3",lambda:all(c.split(c.join(f))==f for f in([""],["",""],["a,b",'q"'],['""'],[" a ","b"],['a"b'],["\n"])) and c.join(["a","b,c"," d"])=='a,"b,c", d' and c.split(c.join(["a;b","c,d"],";"),";")==["a;b","c,d"])
ord_=["1.0.0-alpha","1.0.0-alpha.1","1.0.0-alpha.beta","1.0.0-beta","1.0.0-beta.2","1.0.0-beta.11","1.0.0-rc.1","1.0.0","1.0.1","1.10.0","2.0.0"]
ck("sem1",lambda:all(s.compare(ord_[a],ord_[b])==(a>b)-(a<b) for a in range(11) for b in range(11)))
ck("sem2",lambda:s.compare("1.0.0+a","1.0.0+b")==0 and s.compare("1.0.0-0a","1.0.0-1")==1 and s.compare("1.0.0+001","1.0.0")==0 and s.compare("1.0.0--1","1.0.0-1")==1)
ck("sem3",lambda:all(ve("semver",s.compare,x,"1.0.0") for x in("01.0.0","1.0","1.0.0-","1.0.0-01","1.0.0-a..b","1.0.0+","v1.0.0","1.0.0.0","1.0.0-a_b","")))
ck("wrp1",lambda:w.wrap("the quick brown fox",9)==["the quick","brown fox"] and w.wrap("",5)==[] and w.wrap("   \n ",5)==[])
ck("wrp2",lambda:w.wrap("ab abcdefgh x",3) in (["ab","abc","def","gh","x"],["ab","abc","def","gh x"][:4]) and all(len(x)<=3 for x in w.wrap("ab abcdefgh x",3)))
ck("wrp3",lambda:w.wrap("a b\nc\n\n\n \nd",9)==["a b c","","d"] and w.wrap("\n\na\n\n",9)==["a"])
ck("wrp4",lambda:ve("wrap",w.wrap,"a",0))
class Clk:
    t=0
    def __call__(s): return s.t
def lru1():
    k=Clk();x=l.LRU(2,10,k);x.set("a",1);x.set("b",2);x.get("a");x.set("c",3);return x.get("b") is None and x.get("a")==1 and x.get("c")==3 and len(x)==2
def lru2():
    k=Clk();x=l.LRU(2,10,k);x.set("a",1);k.t=9;y=x.get("a");k.t=10;return y==1 and x.get("a",7)==7 and len(x)==0
def lru3():
    k=Clk();x=l.LRU(2,10,k);x.set("old",1);k.t=5;x.set("live",2);x.get("old");k.t=11;x.set("n",3);return x.get("live")==2 and x.get("n")==3
def lru4():
    k=Clk();x=l.LRU(2,10,k);x.set("a",1);x.set("b",2);x.set("a",None);x.set("c",1);return x.get("a",5) is None and x.get("b",5)==5
for n,f in(("lru1",lru1),("lru2",lru2),("lru3",lru3),("lru4",lru4)): ck(n,f)
ck("lru5",lambda:ve("lru",l.LRU,0,1,Clk()) and ve("lru",l.LRU,1,0,Clk()))
def T(x): return [tuple(y) for y in x]
def iv1():
    a=[(5,7),(1,3),(3,4),(9,9),(6,8)];b=list(a);return T(i.merge(a))==[(1,4),(5,8)] and a==b
ck("int1",iv1); ck("int2",lambda:ve("interval",i.merge,[(3,1)]) and ve("interval",i.subtract,[(1,2)],[(3,1)]))
ck("int3",lambda:T(i.subtract([(0,10),(20,30)],[(2,3),(5,5),(8,22),(29,40)]))==[(0,2),(3,8),(22,29)] and T(i.subtract([(0,10)],[(5,5)]))==[(0,10)] and T(i.subtract([(1,2)],[(0,9)]))==[])
m=lambda *a:g.match(*a)
ck("glb1",lambda:m("*.py","a.py") and not m("*.py","d/a.py") and m("**.py","d/a.py") and m("**","a/b") and not m("a","ab") and not m("A","a"))
ck("glb2",lambda:m("a/**/b","a/b") and m("a/**/b","a/x/y/b") and not m("a/**/b","ab") and not m("a/**/b","a/xb"))
ck("glb3",lambda:m("a?c","abc") and not m("a?c","a/c") and m("[a-c]x","bx") and not m("[!a]x","ax") and not m("[!a]x","/x") and m("[!a]x","bx") and m("a.c","a.c") and not m("a.c","abc"))
ck("glb4",lambda:ve("globber",g.match,"[ab","a"))
print(json.dumps(dict(ok=sum(res.values()),n=len(res),bad=[k for k,v in res.items() if not v])))
