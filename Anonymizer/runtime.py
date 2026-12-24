"""Stage only the components of the PDF app. Never copy a user profile or its caches."""
from pathlib import Path
import csv, sys, os, shutil
from concurrent.futures import ThreadPoolExecutor
from email.parser import BytesParser

base = Path(os.environ["LOCALAPPDATA"]) / "pii-local"
python = Path(sys.base_prefix)
lib = Path(sys.prefix) / 'Lib' / 'site-packages'
stage = Path(sys.argv[1]).resolve()
runtime = stage/'runtime'
pydir = runtime/'python'
copies = {}
packages = []


def add(src, dest):
    if src.is_file() and not src.is_symlink():
        copies[dest] = src


def copy(pair):
    dest, src = pair
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dest)


if sys.version_info[:2] != (3,12) or not lib.parent.parent.samefile(base/'.venv'):
    raise RuntimeError('Build with Python 3.12 from pii-local')
from PIL import Image, features
if not hasattr(Image.Image, "has_transparency_data") or not all(features.check(name) for name in ("jpg", "webp", "libtiff")):
    raise RuntimeError('Install Pillow with JPEG, WebP and TIFF support in pii-local')
runtime.mkdir(parents=True, exist_ok=False)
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
    meta = BytesParser().parsebytes((info/'METADATA').read_bytes(), headersonly=True)
    packages.append(f"{meta['Name']}=={meta['Version']}")
    with (info/'RECORD').open(encoding='utf8') as f:
        for path,*_ in csv.reader(f):
            rel=Path(path)
            if (rel.is_absolute() or '..' in rel.parts or '__pycache__' in rel.parts or
                rel.name in ('direct_url.json','REQUESTED','INSTALLER','RECORD') or
                rel.suffix.lower() in ('.pyc','.pyo','.lib','.pdb','.pth','.exe','.bat','.pdf','.docx','.pfx','.key') or
                'tests' in rel.parts or rel.parts[:2]==('torch','include')):
                continue
            add(lib/rel, pydir/'Lib'/'site-packages'/rel)
for what,names in [('models/rubert',('model.safetensors','config.json','tokenizer.json','tokenizer_config.json','README.md','LICENSE')),
                   ('tessdata',('LICENSE','rus.traineddata','eng.traineddata')),
                   ('pii-guard',('LICENSE','NOTICE'))]:
    for name in names:
        add(base/what/name, runtime/what/name)
        if name != 'NOTICE' and runtime/what/name not in copies:
            raise FileNotFoundError(str(base/what/name))

roots = [p.resolve() for p in (python, lib, base/'models'/'rubert', base/'tessdata', base/'pii-guard')]
for target, source in copies.items():
    path = source.resolve()
    if not target.is_relative_to(runtime) or not any(path.is_relative_to(root) for root in roots):
        raise ValueError('Unexpected package file: ' + str(target))
for name in ('python.exe','python312.dll','LICENSE.txt'):
    if pydir/name not in copies:
        raise FileNotFoundError(name)
(stage/'packages.txt').write_text('\n'.join(sorted(packages))+'\n', encoding='utf8')
print('Preparing',len(copies),'files',flush=True)
with ThreadPoolExecutor(6) as pool:
    list(pool.map(copy,copies.items()))
(pydir/'python312._pth').write_text('.\nLib\nDLLs\nLib\\site-packages\n',encoding='ascii')
print('Staged offline components',flush=True)

