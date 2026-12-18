from pathlib import Path
import subprocess, json, os,sys
import pymupdf as fitz
here=Path(__file__).parent
app=Path('Anonymizer')
base=Path(os.environ['LOCALAPPDATA'])/'pii-local'
code=b'\n'.join((app/name).read_bytes() for name in ['core.py','worker.py'])
p=subprocess.Popen([sys.executable,'-I','-B','-u','-X','utf8','-c',f'import sys;exec(compile(sys.stdin.buffer.read({len(code)}), "engine", "exec"))',str(base)],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
p.stdin.write(code)
def ask(op, bad=False, **params):
    p.stdin.write((json.dumps(dict(op=op,**params))+'\n').encode())
    p.stdin.flush()
    while True:
        r=p.stdout.readline()
        assert r
        if not r.startswith(b'APP '):continue
        answer=json.loads(r[4:])
        if answer['kind']=='progress':print(answer['message']);continue
        if bad:
            assert answer['kind']=='error', answer
            print(answer['message']);return
        assert answer['kind']=='ok',answer
        return answer
try:
    tmp=here/'Синтетика.pdf'
    with fitz.open() as f:
        pg=f.new_page(width=560,height=330)
        pg.insert_font(fontname='arial',fontfile='C:/Windows/Fonts/arial.ttf')
        pg.insert_text((40,60),'Судья А.А.Сидоров рассмотрел дело.\nДокумент предоставлен в суд.',fontname='arial',fontsize=17)
        f.save(tmp)
    for file in [tmp,here.parent/'names_passport_scan.pdf',here.parent/'orientation_scans.pdf',here.parent/'size_cap_tiny.pdf']:
        print('open',file)
        n=ask("open",path=str(file))['count']
        assert ask("view",index=0,angle=0)['image']
        if file.stem=='size_cap_tiny':
            ask('save',bad=True,cap=True,path=str(here/'tiny_failed.pdf'),pages=[dict(angle=0,boxes=[[0,0,.5,.5]])])
            continue
        pages=ask('scan',angles=[None]*n,types=['PERSON','PASSPORT'])['pages']
        print([(page['angle'],len(page['boxes']),page['note']) for page in pages])
        output=here/(file.stem+'_out.pdf')
        if output.exists(): output.unlink()
        ask('save',bad=True,cap=False,path=str(file),pages=pages)
        print(ask('save',cap=file.stem=='names_passport_scan',path=str(output),pages=pages))
        if file==tmp: assert len(pages[0]['boxes'])==1
        if n==4: assert [v['angle'] for v in pages]==[0,270,180,90]
finally:
    p.stdin.close()
    p.wait()


