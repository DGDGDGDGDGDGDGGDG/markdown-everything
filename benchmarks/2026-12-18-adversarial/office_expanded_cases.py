import sys,json,time,zipfile,subprocess,shutil,os,tempfile
from pathlib import Path
sys.stdout.reconfigure(encoding='utf-8',errors='replace');ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import openpyxl
(ROOT/'tmp').mkdir(exist_ok=True)
B=Path(tempfile.mkdtemp(prefix='campaign-office-expanded-',dir=ROOT/'tmp'));print('Evidence:',B,flush=True);O=B/'originals';O.mkdir()
SO='C:/Program Files/LibreOffice/program/soffice.exe';PY=sys.executable;cases=[];builds=[]
def add(p,tokens,feature):cases.append((p,tokens,feature))
rtf=O/'legacy.rtf';rtf.write_text(r'{\rtf1\ansi\deff0 {\fonttbl{\f0 Arial;}}\f0 LEGACY-SENTINEL-742\par Bold {\b STRONG742} and H{\sub 2}O\par\trowd\cellx3000\cellx6000 A742\cell B742\cell\row }',encoding='ascii');add(rtf,['LEGACY-SENTINEL-742','STRONG742','A742','B742'],'RTF text, table, bold, subscript')
for ext in ['doc','odt']:
 r=subprocess.run([SO,f'-env:UserInstallation={(B/("profile-"+ext)).as_uri()}','--headless','--convert-to',ext,'--outdir',str(O),str(rtf)],capture_output=True,text=True,timeout=90);builds.append(dict(ext=ext,exit=r.returncode,stdout=r.stdout,stderr=r.stderr));p=O/('legacy.'+ext)
 if p.exists():add(p,['LEGACY-SENTINEL-742','STRONG742','A742','B742'],'LibreOffice-generated legacy '+ext)
w=openpyxl.Workbook();s=w.active;s.append(['key','value']);s.append(['XLS742',123]);s['C2']='=B2*2';s['B2'].number_format='$0.00';s.row_dimensions[2].hidden=True;w.save(O/'source.xlsx')
r=subprocess.run([SO,f'-env:UserInstallation={(B/"profile-xls").as_uri()}','--headless','--convert-to','xls','--outdir',str(O),str(O/'source.xlsx')],capture_output=True,text=True,timeout=90);builds.append(dict(ext='xls',exit=r.returncode,stdout=r.stdout,stderr=r.stderr))
if (O/'source.xls').exists():add(O/'source.xls',['XLS742','123','Hidden rows'],'legacy XLS currency/formula/hidden row')
for n in [20000,20001,100000]:
 w=openpyxl.Workbook();s=w.active
 for i in range(1,n+1):s.cell(i,1,f'CELL{i}')
 p=O/f'large-{n}.xlsx';w.save(p);add(p,['CELL1',f'CELL{min(n,20000)}'],'dense workbook boundary '+str(n))
w=openpyxl.Workbook();w.active['A1']='TOP742';w.active['XFD1048576']='FAR742';p=O/'sparse.xlsx';w.save(p);add(p,['TOP742','FAR742'],'extreme last Excel cell sparse grid')
p=O/'book.epub'
with zipfile.ZipFile(p,'w') as z:
 z.writestr('mimetype','application/epub+zip',compress_type=zipfile.ZIP_STORED)
 z.writestr('META-INF/container.xml','<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
 z.writestr('OEBPS/content.opf','<?xml version="1.0"?><package version="2.0" unique-identifier="BookId" xmlns="http://www.idpf.org/2007/opf"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Known Book742</dc:title><dc:identifier id="BookId">known742</dc:identifier><dc:language>en</dc:language></metadata><manifest><item id="one" href="one.xhtml" media-type="application/xhtml+xml"/></manifest><spine><itemref idref="one"/></spine></package>')
 z.writestr('OEBPS/one.xhtml','<html xmlns="http://www.w3.org/1999/xhtml"><head><title>EPUB742</title></head><body><h1>EPUB-SENTINEL742</h1><p>First <strong>BOLD742</strong> paragraph.</p><table><tr><td>A742</td><td>B742</td></tr></table></body></html>')
add(p,['EPUB-SENTINEL742','BOLD742','A742','B742'],'EPUB fallback, heading/bold/table')
(O/'missingpart.xlsx').write_bytes(b'not a zip');add(O/'missingpart.xlsx',[],'bad ZIP CLI error')
ledger=[]
for i,(p,must,features) in enumerate(cases,1):
 d=B/f'case-{i:02d}';d.mkdir(exist_ok=True);copy=d/p.name;shutil.copy2(p,copy);t=time.monotonic();rec=dict(id=f'office-extra-{i:02d}',name=p.name,features=features,expected_tokens=must,native_attempted=True,ocr_attempted=False,vlm_attempted=False,decoration_attempted=False)
 try:
  r=subprocess.run([PY,str(ROOT/'convert.py'),str(copy)],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=120,env={**os.environ,'PYTHONIOENCODING':'utf-8'});rec.update(exit_status=r.returncode,stdout=r.stdout,stderr=r.stderr)
  checks=list(d.glob('* - PDF check*/check.txt'));rec['check']=checks[0].read_text(encoding='utf-8') if checks else ''
  out=copy.with_suffix('.md');text=out.read_text(encoding='utf-8') if out.exists() else '';rec.update(native_completed=out.exists(),missing=[s for s in must if s not in text],output=str(out.relative_to(ROOT)) if out.exists() else None)
 except subprocess.TimeoutExpired:rec.update(timeout=True,native_completed=False)
 rec['seconds']=round(time.monotonic()-t,3);ledger.append(rec);(B/'ledger.json').write_text(json.dumps(ledger,indent=2),encoding='utf-8');print(rec['id'],p.name,rec.get('exit_status'),rec.get('missing'),rec['seconds'],flush=True)
(B/'builds.json').write_text(json.dumps(builds,indent=2),encoding='utf-8')
