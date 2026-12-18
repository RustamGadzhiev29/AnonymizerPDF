"""Stage only the components of the PDF app. Never copy a user profile or its caches."""
from pathlib import Path
import csv, sys, os, shutil
from concurrent.futures import ThreadPoolExecutor
import json

project = Path(__file__).resolve().parent
base = Path(os.environ["LOCALAPPDATA"]) / "pii-local"
python = Path(sys.base_prefix)
lib = Path(sys.prefix) / 'Lib' / 'site-packages'
stage = project.parent/'work'/'desktop'/'portable'
runtime = stage/'runtime'
pydir = runtime/'python'
copies = {}


def add(src, dest):
    if src.is_file() and not src.is_symlink():
        copies[dest] = src


def copy(pair):
    dest, src = pair
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dest)


assert sys.version_info[:2] == (3,12) and lib.parent.parent.samefile(base/'.venv')
for name in ['python.exe','python312.dll','python3.dll','vcruntime140.dll','vcruntime140_1.dll','LICENSE.txt']:
    add(python/name, pydir/name)
for dll in (python/'DLLs').iterdir():
    if dll.suffix.lower() in ('.dll','.pyd') and not dll.name.startswith(('_test','_tkinter','tcl','tk8')):
        add(dll,pydir/'DLLs'/dll.name)
for py in (python/'Lib').rglob('*.py'):
    rel = py.relative_to(python)
    if set(rel.parts) & {'test','idlelib','site-packages','ensurepip','venv','turtledemo','tkinter','__pycache__'}:
        continue
    add(py,pydir/rel)
for info in lib.glob('*.dist-info'):
    if info.name.startswith("pip-"):
        continue
    with (info/'RECORD').open(encoding='utf8') as f:
        for path,*_ in csv.reader(f):
            rel=Path(path)
            if (rel.is_absolute() or '..' in rel.parts or '__pycache__' in rel.parts or
                rel.name in ('direct_url.json','REQUESTED','INSTALLER','RECORD') or
                rel.suffix in ('.pyc','.pyo','.lib','.pdb','.pth','.exe','.bat') or
                'tests' in rel.parts or rel.parts[:2]==('torch','include')):
                continue
            add(lib/rel, pydir/'Lib'/'site-packages'/rel)
for what,names in [('models/rubert',('model.safetensors','config.json','tokenizer.json','tokenizer_config.json','README.md','LICENSE')),
                   ('tessdata',('LICENSE','rus.traineddata','eng.traineddata')),
                   ('pii-guard',('LICENSE','NOTICE'))]:
    for name in names:
        add(base/what/name, runtime/what/name)

print('Preparing',len(copies),'files',flush=True)
with ThreadPoolExecutor(6) as pool:
    list(pool.map(copy,copies.items()))
(pydir/'python312._pth').write_text('.\nLib\nDLLs\nLib\\site-packages\n',encoding='ascii')
print('Staged offline components',flush=True)

