import sys,json,time,shutil,traceback,zipfile,tempfile
from pathlib import Path
from unittest.mock import patch
sys.stdout.reconfigure(encoding="utf-8",errors="replace")
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import convert,office,sheets
import openpyxl
from openpyxl.styles import Font
from openpyxl.comments import Comment
from openpyxl.worksheet.table import Table
from pptx import Presentation
from pptx.util import Inches
(ROOT/'tmp').mkdir(exist_ok=True)
BASE=Path(tempfile.mkdtemp(prefix='campaign-office-',dir=ROOT/'tmp')); print('Evidence:',BASE,flush=True)
originals=BASE/'originals';originals.mkdir()
cases=[]
def add(name,features,expected):
 p=originals/name;cases.append((p,features,expected));return p
csvs=[('quoted.csv','a,b\n"x,y","first\nsecond"\n','utf-8',['x,y','first / second']),('utf16.csv','a,b\n中文,한글\n','utf-16',['中文','한글']),('utf16be.csv','a,b\n中文,한글\n','utf-16-be',['中文','한글']),('cp1252.csv','a,b\ncafé,£5\n','cp1252',['café','£5']),('single.tsv','one\ttwo\nthree\tfour\n','utf-8',['one | two','three | four']),('ragged.csv','a,b\nx,y,z\nq\n','utf-8',['x | y | z']),('cr.csv','a,b\n"left\rright",x\n','utf-8',['left / right']),('unclosed.csv','a,b\n"unterminated,x\n','utf-8',['unterminated']),('quotes.csv','a,b\n"a""b",c\n','utf-8',['a"b']),('empty.csv','','utf-8',['empty file']),('markdown.csv','a,b\n# head,**bold**\n<script>,[x](https://example.test)\n','utf-8',['# head']),('semi.csv','a;b\n1;2\n','utf-8',['1 | 2']),('unicode.csv','a,b\nمرحبا,שלום\n','utf-8',['مرحبا','שלום'])]
for name,text,enc,must in csvs:add(name,'delimited '+enc,must).write_bytes(text.encode(enc))
for name,build,must in [
 ('header.xlsx',lambda w:(setattr(w.active.oddHeader.center,'text','HEADER-ONLY-742'),setattr(w.active.oddFooter.center,'text','FOOTER-ONLY-951')),['HEADER-ONLY-742','FOOTER-ONLY-951']),
 ('formats.xlsx',lambda w:None,['literal']),
 ('hidden.xlsx',lambda w:(setattr(w.active.row_dimensions[1],'hidden',True),setattr(w.active.column_dimensions['A'],'hidden',True)),['Hidden rows','Hidden columns','ANCHOR']),
 ('notes.xlsx',lambda w:setattr(w.active['A1'],'comment',Comment('note | comment\nnext','Tester')),['note | comment']),
 ('links.xlsx',lambda w:setattr(w.active['A1'],'hyperlink','https://example.test/a#b'),['https://example.test/a#b']),
 ('table.xlsx',lambda w:w.active.add_table(Table(displayName='SALES742',ref='A1:B2')),['SALES742']),
 ('formula.xlsx',lambda w:setattr(w.active['B2'],'value','=SUM(1,2)'),['SUM(1,2)']),
 ('strike.xlsx',lambda w:setattr(w.active['A1'],'font',Font(strike=True)),['struck through']),
 ]:
 w=openpyxl.Workbook();w.active.append(['ANCHOR','Value']);w.active.append(['item',1]);build(w)
 if name=='formats.xlsx':w.active['B2']=.15;w.active['B2'].number_format='0"% literal"';must=['0% literal']
 w.save(add(name,'workbook '+name,must))
for name,body,must in [
 ('superscript.docx','<w:p><w:r><w:t>H</w:t></w:r><w:r><w:rPr><w:vertAlign w:val="subscript"/></w:rPr><w:t>2</w:t></w:r><w:r><w:t>O</w:t></w:r></w:p>',['<sub>2</sub>']),
 ('hidden.docx','<w:p><w:r><w:rPr><w:vanish/></w:rPr><w:t>HIDDEN-982</w:t></w:r></w:p>',['HIDDEN-982']),
 ('unicode.docx','<w:p><w:r><w:t>中文 한국어 مرحبا שלום é 👩‍💻</w:t></w:r></w:p>',['中文','한국어','مرحبا','שלום']),
 ('controls.docx','<w:p><w:r><w:t>before</w:t><w:tab/><w:t>after</w:t><w:br/><w:t>end</w:t></w:r></w:p>',['before','after','end'])]:
 with zipfile.ZipFile(add(name,'word XML fixture '+name,must),'w') as z:
  z.writestr('[Content_Types].xml','<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
  z.writestr('_rels/.rels','<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
  z.writestr('word/document.xml','<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>BODY-ANCHOR</w:t></w:r></w:p>'+body+'<w:sectPr/></w:body></w:document>')
for name in ['notes.pptx','hidden.pptx','tables.pptx','superscript.pptx']:
 p=Presentation();s=p.slides.add_slide(p.slide_layouts[6]);s.shapes.add_textbox(Inches(1),Inches(1),Inches(6),Inches(1)).text='SLIDE-ANCHOR'
 if name=='notes.pptx':s.notes_slide.notes_text_frame.text='NOTES-782';must=['NOTES-782']
 elif name=='hidden.pptx':s._element.set('show','0');must=['Hidden slides']
 elif name=='tables.pptx':s.shapes.add_table(2,2,Inches(1),Inches(3),Inches(6),Inches(1)).table.cell(0,0).text='a|b\nnext';must=['a\\|b<br>next']
 else:
  r=s.shapes[0].text_frame.paragraphs[0].add_run();r.text='2';r._r.get_or_add_rPr().set('baseline','30000');must=['<sup>2</sup>']
 p.save(add(name,'powerpoint '+name,must))
for ext in ['docx','pptx','xlsx']:add('corrupt.'+ext,'malformed archive',[]).write_bytes(b'not a zip')
from PIL import Image,ImageDraw,ImageFont
img=Image.new('RGB',(900,160),'white');draw=ImageDraw.Draw(img);draw.text((25,30),'OCR SENTINEL 742',fill='black',font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',48));img.save(BASE/'image.png')
p=Presentation();sl=p.slides.add_slide(p.slide_layouts[6]);sl.shapes.add_picture(str(BASE/'image.png'), Inches(1), Inches(1),width=Inches(7));p.save(add('picture.pptx','embedded image OCR',['OCR','742']))
w=openpyxl.Workbook();w.active['A1']='image test';w.active.add_image(openpyxl.drawing.image.Image(BASE/'image.png'),'A3');w.save(add('picture.xlsx','embedded image OCR',['OCR','742']))
ledger=[]
for n,(src,features,must) in enumerate(cases,1):
 folder=BASE/f'case-{n:02d}';folder.mkdir(exist_ok=True);copied=folder/src.name;shutil.copy2(src,copied);events=[];original_ocr=office.ocr_words
 def ocr(*a,**k):events.append('ocr');return original_ocr(*a,**k)
 start=time.monotonic();row=dict(id=f'office-{n:02d}',name=src.name,features=features,expected_tokens=must,native_attempted=True,vlm_attempted=False,decoration_attempted=False)
 try:
  with patch.object(office,'ocr_words',ocr):out,check,flags=convert.convert_file(copied)
  # Read saved check list before extracted document text.
  warning=(check/'check.txt').read_text(encoding='utf-8') if (check/'check.txt').exists() else ''
  text=out.read_text(encoding='utf-8');row.update(native_completed=True,flags=flags,warning=warning,missing=[t for t in must if t not in text],output=str(out.relative_to(ROOT)),error=None)
 except Exception as e:row.update(native_completed=False,error=repr(e),missing=must,flags=[])
 row.update(seconds=round(time.monotonic()-start,3),ocr_calls=len(events),ocr_attempted=bool(events));ledger.append(row)
 (BASE/'ledger.json').write_text(json.dumps(ledger,ensure_ascii=False,indent=2),encoding='utf-8')
 print(row['id'],src.name,row.get('missing'),row.get('error'),flush=True)
