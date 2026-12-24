"""Fixtures and independent checks for the desktop build's additional input formats."""
import hashlib
from pathlib import Path
import sys
from zipfile import ZipFile
from xml.etree import ElementTree

import numpy as np
import pymupdf as fitz
from PIL import Image

root = Path(sys.argv[2])
source = root/"scan.jpg"
word = root/"input.docx"
ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def original_hash():
    return hashlib.sha256(source.read_bytes()+word.read_bytes()).hexdigest()


def create(page):
    source.write_bytes(page.get_pixmap(dpi=300).tobytes("jpg", jpg_quality=97))
    with ZipFile(word, "w") as z:
        z.writestr("[Content_Types].xml", """<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
          <Default Extension="xml" ContentType="application/xml"/>
          <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
        </Types>""")
        z.writestr("word/document.xml", f"""<w:document xmlns:w="{ns}"><w:body>
          <w:p><w:r><w:t>Свидетель Пет</w:t></w:r><w:r><w:t>ров Иван Иванович подписал акт.</w:t></w:r></w:p>
          <w:tbl><w:tr><w:tc><w:p><w:r><w:t>Паспорт: 99 98 000002.</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
          <w:p><w:del><w:r><w:delText>removed</w:delText></w:r></w:del><w:r><w:t>Почта: demo@example.com</w:t></w:r></w:p>
        </w:body></w:document>""")
        z.writestr("word/comments.xml", f'<w:comments xmlns:w="{ns}"><w:comment>secret</w:comment></w:comments>')
        z.writestr("word/header1.xml", f'<w:hdr xmlns:w="{ns}"><w:p><w:r><w:t>private</w:t></w:r></w:p></w:hdr>')
    (root/"original.sha256").write_text(original_hash(), encoding="ascii")


def check(page):
    assert original_hash() == (root/"original.sha256").read_text("ascii")
    with ZipFile(root/"masked.docx") as z:
        assert set(z.namelist()) == {"[Content_Types].xml", "_rels/.rels", "word/document.xml"}
        doc = ElementTree.fromstring(z.read("word/document.xml"))
        text = "\n".join("".join(p.itertext()) for p in doc.iter("{"+ns+"}p"))
        assert text == (root/"masked.txt").read_text("utf-8")
    with Image.open(source) as original:
        before = np.array(original)
    for suffix in ("png", "jpg"):
        with Image.open(root/("masked."+suffix)) as result:
            after = np.array(result)
            assert before.shape == after.shape
            for key in ("Иванов И.О.", "И. О. Кузнецов", "Петров Иван Иванович", "99 99", "000001", "99 98 000002",
                        "подписал заключение", "15.04.2022", "demo@example.com"):
                area = page.search_for(key)[0] * fitz.Matrix(300/72, 300/72)
                x0, y0, x1, y1 = map(round, area)
                clip = np.s_[y0+15:y1-12, x0+5:x1-5]
                if key in ("подписал заключение", "15.04.2022", "demo@example.com"):
                    assert abs((before[clip] < 140).mean() - (after[clip] < 140).mean()) < .08, (suffix, key)
                else:
                    assert (after[clip].max(axis=2) < 20).mean() > .68, (suffix, key)
    with fitz.open(root/"masked.pdf") as pdf:
        assert len(pdf) == 1 and not pdf[0].get_text() and len(pdf[0].get_images()) == 1
    print("Checked masks, unmasked areas, original files and contents of clean DOCX.")


fitz.TOOLS.set_small_glyph_heights(True)
with fitz.open(root/"names_passport_native.pdf") as document:
    {"create": create, "check": check}[sys.argv[1]](document[0])
