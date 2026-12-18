"""Build from an existing staged runtime and a compiled AnonymizerPDF.exe."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import sys

here = Path(__file__).resolve().parent
root = here.parent
dist = root / 'outputs'
tmp = root / 'work' / 'desktop'
stage = tmp / 'portable'
if '--runtime' in sys.argv:
    with ZipFile(tmp/'components.zip','w',compression=ZIP_DEFLATED,compresslevel=3) as out:
        for f in sorted((stage/'runtime').rglob('*')):
            if f.is_file():
                out.write(f,f.relative_to(stage))

with ZipFile(tmp/'application.zip','w',compression=ZIP_DEFLATED) as out:
    for name in ('Инструкция.txt','AnonymizerPDF.exe'):
        out.write(dist/name,name)
    out.write(next(stage.glob('runtime/python/Lib/site-packages/pymupdf-*.dist-info/licenses/GNU_AFFERO_GPL_3.0.txt')),'COPYING.txt')
    for name in ('Main.xaml','core.py','worker.py','Desktop.cs','LocalEngine.cs','App.ico','Setup.cs','build.ps1','runtime.py','bundle.py','setup.ps1','README.md'):
        out.write(here/name,'src/'+name)

