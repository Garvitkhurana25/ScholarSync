"""Build the Word version of the project documentation from PROJECT_DOCUMENTATION.md.

    python docs/md_to_docx.py

Formatting rules for the Word file: Times New Roman everywhere, 12 pt body text,
14 pt headings, justified paragraphs (figures and their captions stay centred).
Supports the small Markdown subset used in the document: ##/### headings,
paragraphs, "- " and "1. " lists, pipe tables, images with an italic caption
line, **bold** and `code` spans.
"""
import os
import re
import struct
import sys

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH as AL
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, 'PROJECT_DOCUMENTATION.md')
OUT = os.path.join(HERE, 'ScholarSync_Project_Documentation.docx')

FONT = 'Times New Roman'
BODY, HEAD = Pt(12), Pt(14)


def png_size(path):
    with open(path, 'rb') as fh:
        return struct.unpack('>II', fh.read(24)[16:24])


def set_fonts(element_rpr):
    fonts = element_rpr.find(qn('w:rFonts'))
    if fonts is None:
        fonts = element_rpr.makeelement(qn('w:rFonts'), {})
        element_rpr.append(fonts)
    for theme in ('w:asciiTheme', 'w:hAnsiTheme', 'w:eastAsiaTheme', 'w:cstheme'):
        if fonts.get(qn(theme)) is not None:
            del fonts.attrib[qn(theme)]
    for attr in ('w:ascii', 'w:hAnsi', 'w:eastAsia', 'w:cs'):
        fonts.set(qn(attr), FONT)


def style_run(run, size, bold=None, italic=None):
    run.font.name = FONT
    run.font.size = size
    run.font.color.rgb = RGBColor(0, 0, 0)
    set_fonts(run._element.get_or_add_rPr())
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic


def add_inline(par, text, size=BODY):
    for part in re.split(r'(\*\*[^*]+\*\*|`[^`]+`)', text):
        if not part:
            continue
        bold = part.startswith('**')
        clean = part[2:-2] if bold else part.strip('`') if part.startswith('`') else part
        style_run(par.add_run(clean), size, bold=True if bold else None)


def finish(par, align=AL.JUSTIFY, space_after=6):
    par.alignment = align
    par.paragraph_format.space_after = Pt(space_after)


doc = Document()
for name in ('Normal', 'List Bullet', 'List Number', 'Heading 1', 'Heading 2', 'Title'):
    st = doc.styles[name]
    st.font.name = FONT
    st.font.size = HEAD if name.startswith('Heading') else BODY
    st.font.color.rgb = RGBColor(0, 0, 0)
    set_fonts(st.element.get_or_add_rPr())
for sec in doc.sections:
    sec.left_margin = sec.right_margin = Inches(1)
    sec.top_margin = sec.bottom_margin = Inches(0.9)

lines = open(SRC, encoding='utf-8').read().splitlines()
i = 0
# title block
title_par = doc.add_paragraph()
style_run(title_par.add_run('ScholarSync'), HEAD, bold=True)
finish(title_par, AL.CENTER)
sub = doc.add_paragraph()
style_run(sub.add_run('Automated Internship & Scholarship Discovery, Matching and Application Platform'), BODY)
finish(sub, AL.CENTER)
note = doc.add_paragraph()
style_run(note.add_run('Project documentation'), BODY, italic=True)
finish(note, AL.CENTER, 12)

# skip the markdown title block (first 4 lines)
while i < len(lines) and not lines[i].startswith('## '):
    i += 1

while i < len(lines):
    line = lines[i]
    if not line.strip():
        i += 1
        continue
    if line.startswith('## ') or line.startswith('### '):
        level = 1 if line.startswith('## ') else 2
        text = line.lstrip('#').strip()
        if text.startswith('6. Implementation'):
            doc.add_page_break()
        h = doc.add_heading(level=level)
        style_run(h.add_run(text), HEAD, bold=True)
        finish(h, AL.JUSTIFY, 6)
        h.paragraph_format.keep_with_next = True
        i += 1
    elif line.startswith('!['):
        path = os.path.join(HERE, re.match(r'!\[.*?\]\((.*?)\)', line).group(1))
        caption = ''
        if i + 1 < len(lines) and lines[i + 1].startswith('*') and lines[i + 1].endswith('*'):
            caption = lines[i + 1].strip('*')
            i += 1
        w, h_px = png_size(path)
        width = min(6.3, 8.0 * w / h_px)
        par = doc.add_paragraph()
        par.add_run().add_picture(path, width=Inches(width))
        finish(par, AL.CENTER, 2)
        par.paragraph_format.keep_with_next = True
        cap = doc.add_paragraph()
        style_run(cap.add_run(caption), BODY, italic=True)
        finish(cap, AL.CENTER, 10)
        i += 1
    elif line.startswith('|'):
        rows = []
        while i < len(lines) and lines[i].startswith('|'):
            cells = [c.strip().replace('\\|', '|') for c in re.split(r'(?<!\\)\|', lines[i].strip().strip('|'))]
            if not all(set(c) <= set('-: ') for c in cells):
                rows.append(cells)
            i += 1
        table = doc.add_table(rows=len(rows), cols=len(rows[0]))
        table.style = 'Table Grid'
        for ri, row in enumerate(rows):
            for ci, text in enumerate(row):
                par = table.cell(ri, ci).paragraphs[0]
                add_inline(par, text)
                if ri == 0:
                    for run in par.runs:
                        run.bold = True
                finish(par, AL.JUSTIFY, 2)
        doc.add_paragraph().paragraph_format.space_after = Pt(2)
    elif re.match(r'^\d+\. ', line):
        while i < len(lines) and re.match(r'^\d+\. ', lines[i]):
            par = doc.add_paragraph(style='List Number')
            add_inline(par, re.sub(r'^\d+\. ', '', lines[i]))
            finish(par)
            i += 1
    elif line.startswith('- '):
        while i < len(lines) and lines[i].startswith('- '):
            par = doc.add_paragraph(style='List Bullet')
            add_inline(par, lines[i][2:])
            finish(par)
            i += 1
    else:
        par = doc.add_paragraph()
        add_inline(par, line)
        finish(par)
        i += 1

out = OUT
try:
    doc.save(out)
except PermissionError:   # the file is open in Word
    out = OUT.replace('.docx', '_formatted.docx')
    doc.save(out)
    print('NOTE: the original is open in Word; saved a copy instead.')
print('written', out, os.path.getsize(out) // 1024, 'KB')
