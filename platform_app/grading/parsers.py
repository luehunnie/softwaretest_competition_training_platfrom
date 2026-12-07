import csv
import io
import posixpath
import re
import struct
from itertools import groupby
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import olefile
import xlrd

from .models import Document

DOCUMENT_VIEW_EXTENSIONS = {".doc", ".docx", ".md"}
SPREADSHEET_EXTENSIONS = {".xls", ".xlsx", ".csv"}
DOCUMENT_EXTENSIONS = DOCUMENT_VIEW_EXTENSIONS | SPREADSHEET_EXTENSIONS | {".txt"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}
WORDML = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
SHEETML = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL_ID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
ROW_END = "\ufff9"


def read_text(path: Path) -> str:
    data = path.read_bytes()
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("gb18030")


def _flat_text(tables):
    return "\n".join("\t".join(row) for table in tables for row in table)


def _package_images(package, prefix):
    return tuple(
        Path(name).name for name in package.namelist()
        if name.startswith(prefix) and Path(name).suffix.lower() in IMAGE_EXTENSIONS
    )


def _word_paragraph(paragraph):
    parts = {
        WORDML + "t": lambda node: node.text or "",
        WORDML + "tab": lambda node: "\t",
        WORDML + "br": lambda node: "\n",
    }
    return "".join(parts[node.tag](node) for node in paragraph.iter() if node.tag in parts)


def _docx_blocks(node, tables):
    for child in node:
        if child.tag == WORDML + "p":
            text = _word_paragraph(child)
            if text.strip():
                style = child.find(f"{WORDML}pPr/{WORDML}pStyle")
                outline = child.find(f"{WORDML}pPr/{WORDML}outlineLvl")
                heading = outline is not None or (
                    style is not None and style.get(WORDML + "val", "").lower().startswith(("heading", "title", "标题"))
                )
                yield {"type": "heading" if heading else "paragraph", "text": text}
        elif child.tag == WORDML + "tbl":
            yield {"type": "table", "rows": tables[child]}
        else:
            yield from _docx_blocks(child, tables)


def _docx(path):
    with ZipFile(path) as package:
        body = ET.fromstring(package.read("word/document.xml")).find(WORDML + "body")
        images = _package_images(package, "word/media/")
    text = "\n".join(_word_paragraph(p) for p in body.iter(WORDML + "p"))
    tables = {
        table: tuple(
            tuple(
                "\n".join(_word_paragraph(p) for p in cell.iter(WORDML + "p"))
                for cell in row.findall(WORDML + "tc")
            )
            for row in table.findall(WORDML + "tr")
        )
        for table in body.iter(WORDML + "tbl")
    }
    image_labels = tuple(
        node.attrib[attr]
        for node in body.iter() if node.tag.split("}")[-1] in {"docPr", "cNvPr"}
        for attr in ("name", "descr", "title")
        if images and attr in node.attrib
    )
    return Document(path, text, tuple(tables.values()), images, image_labels, tuple(_docx_blocks(body, tables)))


def _u16(data, offset):
    return struct.unpack_from("<H", data, offset)[0]


def _word_fib(word):
    flags = _u16(word, 10)
    if _u16(word, 0) != 0xA5EC or flags & 0x8100:
        raise ValueError("不是受支持的未加密 Word 二进制文档")
    lw_count = 34 + 2 * _u16(word, 32)
    lw_start = lw_count + 2
    pair_start = lw_start + 4 * _u16(word, lw_count) + 2
    return flags, struct.unpack_from("<I", word, lw_start + 12)[0], pair_start


def _word_paragraph_marks(word, papx_index):
    # PAPX stores table row markers and distinguishes paragraph breaks within cells.
    count = (len(papx_index) - 4) // 8
    marks = {}
    for number in struct.unpack_from(f"<{count}I", papx_index, 4 * (count + 1)):
        page = word[512 * number:512 * (number + 1)]
        runs = page[-1]
        for run in range(runs):
            offset = 2 * page[4 * (runs + 1) + 13 * run]
            if not offset:
                continue
            size = 2 * page[offset]
            start = offset + 1
            if not size:
                size = 2 * page[start]
                start += 1
            else:
                size -= 1
            properties = page[start + 2:start + size]
            end = struct.unpack_from("<I", page, 4 * (run + 1))[0]
            if b"\x17\x24\x01" in properties or b"\x4c\x24\x01" in properties:
                marks[end] = ROW_END
            elif b"\x4b\x24\x01" in properties:
                marks[end] = "\x07"
            elif b"\x16\x24\x01" in properties:
                marks[end] = "\v"
    return marks


def _word_pieces(word, clx, main_length, marks):
    offset = 0
    while clx[offset] == 1:
        offset += 3 + _u16(clx, offset + 1)
    size = struct.unpack_from("<I", clx, offset + 1)[0]
    if clx[offset] != 2 or size < 4 or (size - 4) % 12 or offset + 5 + size > len(clx):
        raise ValueError("无效的 Word Piece Table")

    count = (size - 4) // 12
    table = offset + 5
    positions = struct.unpack_from(f"<{count + 1}I", clx, table)
    pieces = []
    for index in range(count):
        length = min(positions[index + 1], main_length) - positions[index]
        if length <= 0:
            break
        fc = struct.unpack_from("<I", clx, table + 4 * (count + 1) + index * 8 + 2)[0]
        compressed = bool(fc & 0x40000000)
        width = 1 if compressed else 2
        start = (fc & 0x3FFFFFFF) // (2 if compressed else 1)
        end = start + length * width
        if end > len(word):
            raise ValueError("Word 文本片段超出文档范围")
        encoding = "cp1252" if compressed else "utf-16-le"
        for position in sorted(fc_end for fc_end in marks if start < fc_end <= end):
            char = word[position - width:position].decode(encoding)
            mark = marks[position]
            if char == "\r" or (char == "\x07" and mark == ROW_END):
                pieces.append(word[start:position - width].decode(encoding))
                pieces.append(mark)
                start = position
        pieces.append(word[start:end].decode(encoding))
    return "".join(pieces)


def _word_content(raw):
    raw = re.sub(r"\x13[^\x13\x14\x15]*(?:\x14([^\x13\x15]*))?\x15", r"\1", raw)
    raw = re.sub(r"[\x00-\x06\x08\x0e-\x1f]", "", raw)
    tables = []
    paragraphs = []
    blocks = []
    for block in re.split(r"[\r\f]", raw):
        block = block.replace("\v", "\n")
        if ROW_END in block:
            rows = tuple(
                tuple(row.removesuffix("\x07").split("\x07"))
                for row in block.split(ROW_END) if row
            )
            tables.append(rows)
            blocks.append({"type": "table", "rows": rows})
        text = block.replace(ROW_END, "\n").replace("\x07", "\t")
        paragraphs.append(text)
        if ROW_END not in block and text.strip():
            blocks.append({"type": "paragraph", "text": text})
    return "\n".join(paragraphs).strip(), tuple(tables), tuple(blocks)


_EMBEDDED_IMAGE = re.compile(
    rb"(?P<png>\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR)"
    rb"|(?P<jpg>\xff\xd8\xff[\xdb\xe0-\xef])"
    rb"|(?P<webp>RIFF....WEBP)", re.DOTALL
)


def _legacy_images(*streams):
    return tuple(
        f"image{index}.{image.lastgroup}"
        for index, image in enumerate(
            (match for stream in streams for match in _EMBEDDED_IMAGE.finditer(stream)), 1
        )
    )


def _doc(path):
    with olefile.OleFileIO(path) as ole:
        word = ole.openstream("WordDocument").read()
        flags, main_length, pair_start = _word_fib(word)
        table = ole.openstream("1Table" if flags & 0x0200 else "0Table").read()
        clx_offset, clx_size = struct.unpack_from("<II", word, pair_start + 33 * 8)
        papx_offset, papx_size = struct.unpack_from("<II", word, pair_start + 13 * 8)
        marks = _word_paragraph_marks(word, table[papx_offset:papx_offset + papx_size]) if papx_size else {}
        raw = _word_pieces(word, table[clx_offset:clx_offset + clx_size], main_length, marks) if main_length else ""
        data = ole.openstream("Data").read() if ole.exists("Data") else b""
    text, tables, blocks = _word_content(raw)
    return Document(path, text, tables, _legacy_images(word, table, data), blocks=blocks)


def _cell_value(value):
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _xls(path):
    data = path.read_bytes()
    with xlrd.open_workbook(file_contents=data) as workbook:
        tables = tuple(
            tuple(tuple(map(_cell_value, sheet.row_values(i))) for i in range(sheet.nrows))
            for sheet in workbook.sheets()
        )
    return Document(path, _flat_text(tables), tables, _legacy_images(data))


def _sheet_strings(node):
    return "".join(
        text.text or "" for text in node.findall(f"{SHEETML}t") + node.findall(f"{SHEETML}r/{SHEETML}t")
    )


def _sheet_rows(root, strings):
    for row in root.findall(f"{SHEETML}sheetData/{SHEETML}row"):
        cells = []
        for cell in row.findall(SHEETML + "c"):
            reference = cell.get("r", "")
            column = 0
            for char in reference:
                if not char.isalpha():
                    break
                column = column * 26 + ord(char) - ord("A") + 1
            if column:
                cells.extend([""] * (column - 1 - len(cells)))
            kind = cell.get("t")
            value = cell.findtext(SHEETML + "v", "")
            if kind == "inlineStr":
                value = _sheet_strings(cell.find(SHEETML + "is"))
            elif kind == "s":
                value = strings[int(value)]
            cells.append(value)
        yield tuple(cells)


def _xlsx(path):
    with ZipFile(path) as package:
        workbook = ET.fromstring(package.read("xl/workbook.xml"))
        rels = ET.fromstring(package.read("xl/_rels/workbook.xml.rels"))
        targets = {
            rel.attrib["Id"]: posixpath.join("xl", rel.attrib["Target"])
            if not rel.attrib["Target"].startswith("/") else rel.attrib["Target"].lstrip("/")
            for rel in rels if rel.get("Type", "").endswith("/worksheet")
        }
        strings = []
        if "xl/sharedStrings.xml" in package.namelist():
            strings = [_sheet_strings(node) for node in ET.fromstring(package.read("xl/sharedStrings.xml"))]
        tables = tuple(
            tuple(_sheet_rows(ET.fromstring(package.read(targets[sheet.attrib[REL_ID]])), strings))
            for sheet in workbook.findall(f"{SHEETML}sheets/{SHEETML}sheet")
            if sheet.attrib[REL_ID] in targets
        )
        images = _package_images(package, "xl/media/")
    return Document(path, _flat_text(tables), tables, images)


def _text_tables(text):
    rows = []
    for line in text.splitlines():
        if "|" in line and line.count("|") >= 2:
            cells = tuple(cell.strip() for cell in line.strip().strip("|").split("|"))
        elif "\t" in line:
            cells = tuple(cell.strip() for cell in line.split("\t"))
        else:
            if rows:
                yield tuple(rows)
                rows = []
            continue
        if not all(re.fullmatch(r":?-{2,}:?", cell) for cell in cells):
            rows.append(cells)
    if rows:
        yield tuple(rows)


_MARKDOWN_HEADING = re.compile(r"^\s{0,3}#{1,6}[ \t]+(.+?)(?:[ \t]+#+)?[ \t]*$")


def _markdown_line_kind(line):
    if not line.strip():
        return "blank"
    if _MARKDOWN_HEADING.match(line):
        return "heading"
    if "|" in line or "\t" in line:
        return "table"
    return "paragraph"


def _markdown_blocks(text):
    for kind, lines in groupby(text.splitlines(), _markdown_line_kind):
        if kind == "heading":
            for line in lines:
                yield {"type": kind, "text": _MARKDOWN_HEADING.match(line)[1]}
        elif kind == "table":
            rows = tuple(
                tuple(cell.strip() for cell in line.strip().strip("|").split("|" if "|" in line else "\t"))
                for line in lines
            )
            rows = tuple(row for row in rows if not all(re.fullmatch(r":?-{2,}:?", cell) for cell in row))
            if rows:
                yield {"type": kind, "rows": rows}
        elif kind == "paragraph":
            yield {"type": kind, "text": "\n".join(lines)}


def parse_document(path: Path) -> Document:
    suffix = path.suffix.lower()
    if suffix in {".doc", ".docx", ".xls", ".xlsx"}:
        return {".doc": _doc, ".docx": _docx, ".xls": _xls, ".xlsx": _xlsx}[suffix](path)
    if suffix not in DOCUMENT_EXTENSIONS:
        raise ValueError(f"不支持的答卷格式：{suffix}")
    text = read_text(path)
    if suffix == ".csv":
        table = tuple(tuple(row) for row in csv.reader(io.StringIO(text)))
        return Document(path, _flat_text((table,)), (table,))
    blocks = tuple(_markdown_blocks(text)) if suffix == ".md" else ()
    return Document(path, text, tuple(_text_tables(text)), blocks=blocks)
