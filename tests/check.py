#!/usr/bin/env python3
"""Vérifications avant mise en ligne : python3 tests/check.py [--live]
 1. syntaxe JS (index.html, admin/index.html, worker)  2. JSON valides + manifest cohérent
 3. (--live) pas de modèle démo / pas de code test  4. chaque modèle : PDF généré avec tous les champs remplis
 (le PV KFC Ouverture est testé avec chaque type de drive). Sort avec un code ≠ 0 s'il y a un problème."""
import sys, os, re, json, glob, subprocess, io, asyncio, threading, http.server, socketserver, functools
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__))); os.chdir(ROOT)
LIVE="--live" in sys.argv; bad=[]
def fail(m): bad.append(m); print("  ✗",m)
def ok(m): print("  ✓",m)
print("1. Syntaxe JS")
for f in ("index.html","admin/index.html"):
    if not os.path.exists(f): continue
    js="\n".join(re.findall(r"<script>([\s\S]*?)</script>",open(f).read())); open("/tmp/_c.js","w").write(js)
    (ok if subprocess.run(["node","--check","/tmp/_c.js"],capture_output=True).returncode==0 else fail)(f)
if os.path.exists("worker/index.js"): (ok if subprocess.run(["node","--check","worker/index.js"],capture_output=True).returncode==0 else fail)("worker/index.js")
print("2. JSON et manifest")
man=json.load(open("models/manifest.json")); ids=[m["id"] for m in man]
if len(ids)!=len(set(ids)): fail("doublons dans le manifest")
for f in glob.glob("models/**/*.json",recursive=True)+glob.glob("*.webmanifest")+glob.glob("**/manifest*.json",recursive=True):
    try: json.load(open(f))
    except Exception as e: fail(f"{f} invalide : {e}")
for i in ids:
    for ext in ("meta.json",i+".pdf"):
        if not os.path.exists(f"models/{i}/{ext}"): fail(f"models/{i}/{ext} manquant")
for d in os.listdir("models"):
    if os.path.isdir("models/"+d) and d not in ids and not d.startswith("."): print("  · dossier hors manifest :",d)
ok(f"{len(ids)} modèles dans le manifest")
if LIVE:
    print("3. Contrôles mise en ligne")
    if any("demo" in i for i in ids) or [p for p in glob.glob("**/*",recursive=True) if "demo" in p.lower() and ".git" not in p]: fail("modèle démo présent")
    else: ok("pas de modèle démo")
    if "IS_TEST_BUILD" in open("index.html").read(): fail("IS_TEST_BUILD présent")
    else: ok("pas de code test")
print("4. PDF de chaque modèle")
from playwright.sync_api import sync_playwright
from pypdf import PdfReader
class Q(http.server.SimpleHTTPRequestHandler):
    def log_message(self,*a): pass
srv=socketserver.TCPServer(("127.0.0.1",0),functools.partial(Q,directory=ROOT)); port=srv.server_address[1]
threading.Thread(target=srv.serve_forever,daemon=True).start()
JS="""async([id,drv])=>{
  const t=await Store.get('templates',id); if(!t) return {err:'modèle absent'};
  const v={}; let n=0;
  for(const f of t.fields){
    if(f.auto==='site-client') v[f.id]='Resto Test'; else if(f.auto==='site-number') v[f.id]='1234'; else if(f.auto==='tech-name') v[f.id]='Tech Test';
    else if(f.type==='text') v[f.id]=/quantité|Nombre/.test(f.label)?'3':'Texte '+(n++);
    else if(f.type==='multiline') v[f.id]='Ligne 1\\nLigne 2';
    else if(f.type==='choice'&&f.options&&f.options.length){ const o=f.options; v[f.id]=(f.label==='Type de drive'&&drv)?drv:(o[(n++)%o.length].label||o[0]); }
    else if(f.type==='check') v[f.id]=true; else if(f.type==='date') v[f.id]='2026-11-25'; else if(f.type==='time') v[f.id]='10:30';
  }
  const d={id:'t',values:v,client:'Test',annex:[]};
  const bytes=await buildPdf(t,d);
  return {len:bytes.byteLength||bytes.length, b64:await new Promise(r=>{const fr=new FileReader();fr.onload=()=>r(fr.result.split(',')[1]);fr.readAsDataURL(new Blob([bytes]))})};
}"""
with sync_playwright() as p:
    b=p.chromium.launch(); pg=b.new_page(); errs=[]; pg.on("pageerror",lambda e:errs.append(str(e)))
    pg.goto(f"http://127.0.0.1:{port}/index.html"); pg.wait_for_timeout(2000)
    pg.evaluate("document.querySelector('#loginOverlay')?.remove();document.querySelectorAll('.modal').forEach(x=>x.remove())")
    pg.evaluate("syncManifest({force:true})"); pg.wait_for_timeout(20000)
    import base64
    for i in ids:
        meta=json.load(open(f"models/{i}/meta.json"))
        cases=[None]
        if i=="tpl-kfcouv01": cases=["Single drive","Dual lane","Face to face",""]
        for drv in cases:
            try:
                r=pg.evaluate(JS,[i,drv])
                if r.get("err"): fail(f"{i} : {r['err']}"); continue
                pdf=PdfReader(io.BytesIO(base64.b64decode(r["b64"])))
                base=len(PdfReader(f"models/{i}/{i}.pdf").pages)
                if len(pdf.pages)<base or r["len"]<2000: fail(f"{i} {drv or ''} : PDF anormal ({len(pdf.pages)} pages pour {base})")
                else: ok(f"{i}{' ['+(drv or 'aucun')+']' if drv is not None else ''} : {len(pdf.pages)} p., {len(meta['fields'])} champs")
            except Exception as e: fail(f"{i} {drv or ''} : {str(e)[:120]}")
    if errs: fail("erreurs JS : "+"; ".join(errs[:3]))
    b.close()
print("\nRÉSULTAT :", "ÉCHEC — "+str(len(bad))+" problème(s)" if bad else "tout est OK"); sys.exit(1 if bad else 0)
