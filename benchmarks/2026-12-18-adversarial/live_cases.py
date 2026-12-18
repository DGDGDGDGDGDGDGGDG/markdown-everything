"""Known-answer PDFs, observed native/OCR calls, and optional live review ledger."""
import sys, json, time, traceback, hashlib
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import pymupdf as fitz
BASE = Path(sys.argv[2]).resolve()
if sys.argv[1] == 'extract':
    BASE.mkdir(parents=True, exist_ok=False)
elif not BASE.is_dir():
    raise SystemExit('Review requires an existing extraction directory')

def dump(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding='utf-8')

def create():
    for name in ['plain', 'flow', 'bars', 'scan', 'code', 'fraction']:
        d=fitz.open(); p=d.new_page(width=600,height=600)
        if name=='plain':
            p.insert_textbox(fitz.Rect(55,55,545,500), 'Known answer plain text.\n'+ ' '.join(f'word{i}' for i in range(60)), fontsize=12)
        elif name=='flow':
            for rect,label in [(fitz.Rect(180,60,420,125),'Start'),(fitz.Rect(180,220,420,285),'Amount > 100?'),(fitz.Rect(30,410,270,475),'Manual review'),(fitz.Rect(330,410,570,475),'Approve')]:
                p.draw_rect(rect); p.insert_textbox(rect+ (10,20,-10,0),label,fontsize=16,align=1)
            for a,b in [((300,125),(300,220)),((240,285),(150,410)),((360,285),(450,410))]:
                p.draw_line(a,b); x,y=b; p.draw_line((x-6,y-12),b);p.draw_line((x+6,y-12),b)
            p.insert_text((160,345),'Yes',fontsize=14);p.insert_text((405,345),'No',fontsize=14)
        elif name=='bars':
            p.insert_text((120,60),'Units sold in Q1',fontsize=20)
            p.draw_line((100,100),(100,460));p.draw_line((100,460),(530,460))
            for val in range(0,41,10):
                y=460-val*8;p.insert_text((60,y),str(val),fontsize=13)
            for x,h,label in [(150,10,'A'),(280,30,'B'),(410,20,'C')]:
                p.draw_rect(fitz.Rect(x,460-h*8,x+65,460),fill=(.2,.4,.7));p.insert_text((x+25,485),label,fontsize=15)
            p.insert_text((245,530),'Product',fontsize=16)
        elif name=='fraction':
            p.insert_text((60,90),'Evaluate the expression:',fontsize=20)
            p.insert_text((260,210),'x + 1',fontsize=22);p.draw_line((245,225),(340,225));p.insert_text((260,257),'x - 2',fontsize=22)
            p.insert_text((350,232),'= 3',fontsize=22)
        elif name in ('scan','code'):
            text='TOTAL 123.45\nINVOICE 7421\nPaid on 18 December 2026' if name=='scan' else 'def choose(x):\n    if x > 3:\n        return "large"\n    return "small"'
            p.insert_text((60,100),text,fontsize=20,fontname='cour' if name=='code' else 'helv')
            image=p.get_pixmap(matrix=fitz.Matrix(2,2)).tobytes('png')
            d.close();d=fitz.open();p=d.new_page(width=600,height=600);p.insert_image(p.rect,stream=image)
        d.save(BASE/(name+'.pdf'));p.get_pixmap(matrix=fitz.Matrix(1.5,1.5)).save(BASE/(name+'.png'));d.close()

def extract():
    import pdf_pipeline, rapidocr_onnxruntime
    original=rapidocr_onnxruntime.RapidOCR
    events=[]
    class ObservedOCR:
        def __init__(self,*a,**k): self.engine=original(*a,**k)
        def __call__(self,*a,**k):
            e={'input':str(a[0]),'attempted':True};events.append(e);s=time.monotonic()
            try:
                answer=self.engine(*a,**k);e['completed']=True;e['lines']=len(answer[0] or []);return answer
            except Exception as ex:e['completed']=False;e['error']=str(ex);raise
            finally:e['seconds']=round(time.monotonic()-s,3)
    rapidocr_onnxruntime.RapidOCR=ObservedOCR
    original_convert=pdf_pipeline.MarkItDown.convert
    native=[]
    def observed_convert(self,*a,**k):
        e={'input':str(a[0])};native.append(e)
        try:r=original_convert(self,*a,**k);e['completed']=True;return r
        except Exception as ex:e['completed']=False;e['error']=str(ex);raise
    pdf_pipeline.MarkItDown.convert=observed_convert
    ledger=[]
    for name in ['plain','flow','bars','scan','code','fraction']:
        s=time.monotonic();events.clear();native.clear();path=BASE/(name+'.pdf');before=hashlib.sha256(path.read_bytes()).hexdigest()
        entry={'id':'live-'+name,'format':'pdf','source':str(path),'expected':{'flow':'Start -> Amount > 100?; Yes -> Manual review; No -> Approve','bars':'Products A=10 B=30 C=20; units sold in Q1','fraction':'(x+1)/(x-2)=3','scan':'TOTAL 123.45; INVOICE 7421; Paid on 18 December 2026','code':'four-space indentation then eight-space return large','plain':'word0 through word59'}[name]}
        try:
            pages=pdf_pipeline.extract_pdf(path,BASE/name)
            entry.update(exit_status=0,pages=len(pages),flagged=sum(bool(p['flags']) for p in pages))
        except Exception as ex: entry.update(exit_status=1,error=str(ex),trace=traceback.format_exc())
        entry.update(seconds=round(time.monotonic()-s,3),native=list(native),ocr=list(events),source_unchanged=before==hashlib.sha256(path.read_bytes()).hexdigest(),vlm='not_requested_yet')
        ledger.append(entry);dump(BASE/'extraction-ledger.json',ledger)

def review():
    import vlm
    ledger=[]
    for name in ['flow','bars','scan','code','fraction']:
        s=time.monotonic()
        try: code=vlm.main([str(BASE/name),'--vlm','--vlm-timeout','180'])
        except Exception as ex: code=1;print(traceback.format_exc())
        ledger.append({'id':'live-'+name,'exit_status':code,'seconds':round(time.monotonic()-s,3)})
        dump(BASE/'review-ledger.json',ledger)
    # Exact-input cache check on one completed result; no extraction is repeated.
    code=vlm.main([str(BASE/'flow'),'--vlm','--vlm-timeout','180'])
    dump(BASE/'cache-check.json',{'exit_status':code,'result':json.loads((BASE/'flow'/'vlm-review.json').read_text(encoding='utf-8'))})

if __name__=='__main__':
    if sys.argv[1]=='extract':create();extract()
    else:review()
