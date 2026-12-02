"""Read Word 97–2003 EDS report paragraphs and tables without an Office suite.

The binary structures are documented in MS-DOC (FIB, CLX, PAPX FKP, and textboxes).
The output is an internal OOXML stream for the existing EDS report parsers.
"""

from __future__ import annotations

from bisect import bisect_right
import io
import struct
import zipfile
from xml.etree import ElementTree as ET

import olefile

OLE_SIGNATURE = bytes.fromhex("d0cf11e0a1b11ae1")
WORD_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MAX_STREAM = 32 * 1024 * 1024
MAX_CHARACTERS = 1_000_000
SUPPORTED_VERSIONS = {0xC1, 0xD9, 0x101, 0x10C, 0x112}
FIB_PAPX = 13
FIB_CLX = 33
FIB_SHAPES = 40
FIB_TEXTBOXES = 56


def _u16(data, offset):
    return struct.unpack_from("<H", data, offset)[0]


def _u32(data, offset):
    return struct.unpack_from("<I", data, offset)[0]


def _slice(data, offset, length):
    if offset < 0 or length < 0 or offset + length > len(data):
        raise ValueError("Invalid binary Word stream offset.")
    return data[offset:offset + length]


def _plc(data, record_size):
    if len(data) < 4 or (len(data) - 4) % (record_size + 4):
        raise ValueError("Invalid binary Word position table.")
    count = (len(data) - 4) // (record_size + 4)
    positions = struct.unpack_from(f"<{count + 1}I", data)
    records = memoryview(data)[4 * (count + 1):]
    return positions, [records[i:i + record_size] for i in range(0, len(records), record_size)]


def _stream(document, name):
    if document.get_size(name) > MAX_STREAM:
        raise ValueError("Binary Word stream exceeds the import limit.")
    with document.openstream(name) as stream:
        return stream.read()


def _pieces(word, clx):
    offset = 0
    while _slice(clx, offset, 1) == b"\x01":
        offset += 3 + _u16(clx, offset + 1)
    if _slice(clx, offset, 1) != b"\x02":
        raise ValueError("Missing Word text piece table.")
    data = _slice(clx, offset + 5, _u32(clx, offset + 1))
    positions, records = _plc(data, 8)
    if positions[0] != 0 or positions[-1] > MAX_CHARACTERS:
        raise ValueError("Invalid binary Word text length.")

    texts, locations = [], []
    for start, end, record in zip(positions, positions[1:], records):
        if end <= start:
            raise ValueError("Unordered binary Word text pieces.")
        fc = _u32(record, 2)
        compressed = bool(fc & 0x40000000)
        width = 1 if compressed else 2
        position = (fc & 0x3fffffff) // (2 if compressed else 1)
        raw = _slice(word, position, (end - start) * width)
        if compressed:
            text = raw.decode("cp1252", errors="replace")
        else:
            text = raw.decode("utf-16-le", errors="surrogatepass")
            if len(text) != end - start:
                # Word positions are measured in UTF-16 code units.
                text = "".join(chr(value) for (value,) in struct.iter_unpack("<H", raw))
        texts.append(text)
        locations.append((start, end, position, width))
    return "".join(texts), locations


def _properties(properties):
    """Yield SPRM opcodes and operands from one paragraph property group."""
    offset = 0
    sizes = (1, 1, 2, 4, 2, 2, None, 3)
    while offset + 2 <= len(properties):
        opcode = _u16(properties, offset)
        offset += 2
        size = sizes[opcode >> 13]
        if size is None:
            if offset >= len(properties):
                break
            if opcode in (0xD606, 0xD608):
                size = _u16(properties, offset) - 1
                offset += 2
            else:
                size = properties[offset]
                offset += 1
                if opcode == 0xC615 and size == 255:
                    # Extended sprmPChgTabs lists deleted and added tab stops.
                    deleted = _slice(properties, offset, 1)[0]
                    added_at = offset + 1 + 4 * deleted
                    added = _slice(properties, added_at, 1)[0]
                    size = 2 + 4 * deleted + 3 * added
        if size < 0 or offset + size > len(properties):
            break
        yield opcode, properties[offset:offset + size]
        offset += size


def _table_properties(properties, data, allow_indirection=True):
    flags = {}
    for opcode, operand in _properties(properties):
        if opcode == 0x6646 and allow_indirection:
            offset = _u32(operand, 0)
            extra = _slice(data, offset + 2, _u16(data, offset))
            flags.update(_table_properties(extra, data, allow_indirection=False))
        elif opcode in (0x2416, 0x2417, 0x244B, 0x244C) and operand:
            flags[opcode] = bool(operand[0])
    return flags


def _paragraphs(word, data, papx, locations, text):
    if not papx:
        return {}
    _, pages = _plc(papx, 4)
    endings = {}
    for record in pages:
        page = _slice(word, (_u32(record, 0) & 0x3fffff) * 512, 512)
        count = page[511]
        bx_start = 4 * (count + 1)
        if bx_start + 13 * count > 511:
            raise ValueError("Invalid Word paragraph property page.")
        for index in range(count):
            pos = 2 * page[bx_start + 13 * index]
            if not pos:
                continue
            size = page[pos]
            pos += 1
            if size:
                length = 2 * size - 1
            else:
                length = 2 * page[pos]
                pos += 1
            props = _slice(page, pos, length)
            flags = _table_properties(props[2:], data)
            if flags:
                endings[_u32(page, 4 * (index + 1))] = flags

    offsets = sorted(endings)
    by_character = {}
    for start, end, offset, width in locations:
        first = bisect_right(offsets, offset)
        last = bisect_right(offsets, offset + (end - start) * width)
        for file_end in offsets[first:last]:
            distance = file_end - offset
            if distance % width == 0:
                position = start + distance // width - 1
                if text[position] in "\r\x07":
                    by_character[position] = endings[file_end]
    return by_character


def _textboxes(table, fib_section, text, textbox_start, textbox_length):
    if not textbox_length:
        return {}
    boxes = fib_section(table, FIB_TEXTBOXES)
    shapes = fib_section(table, FIB_SHAPES)
    positions, records = _plc(boxes, 22)
    anchor_positions, anchors = _plc(shapes, 26)
    positions_by_shape = {_u32(record, 0): cp for cp, record in zip(anchor_positions, anchors)}
    anchored = {}
    for start, end, record in zip(positions, positions[1:], records):
        anchor = positions_by_shape.get(_u32(record, 14))
        if anchor is None:
            continue
        if end < start or end > textbox_length or textbox_start + end > len(text):
            raise ValueError("Invalid Word text box range.")
        anchored[anchor] = (textbox_start + start, textbox_start + end)
    return anchored


def _clean_text(text):
    # Keep the displayed result of a Word field, including nested fields.
    output, hidden = [], []
    for char in text:
        if char == "\x13":
            hidden.append(True)
        elif char == "\x14" and hidden:
            hidden[-1] = False
        elif char == "\x15" and hidden:
            hidden.pop()
        elif not any(hidden):
            if char in "\r\n\x0b":
                output.append("\n")
            elif char == "\t":
                output.append(" ")
            elif char >= " " and char not in "\ufffe\uffff":
                output.append(char)
    return "".join(output).encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace").strip()


def _blocks(text, props, sections, start, end):
    buffer, row, table = [], [], []
    for index in range(start, end):
        char = text[index]
        flags = props.get(index, {})
        row_end = flags.get(0x2417) or flags.get(0x244C)
        cell_end = char == "\x07" or (char == "\r" and flags.get(0x244B))
        if char == "\x08" and index in sections:
            if table:
                yield "table", table
                table = []
            yield from _blocks(text, props, {}, *sections[index])
        elif char == "\x0c":
            if table:
                yield "table", table
                table = []
            yield "page", None
        elif cell_end or row_end:
            cell = _clean_text("".join(buffer))
            buffer.clear()
            if row_end and row and not cell:
                table.append(row)
                row = []
            else:
                row.append(cell)
                if row_end:
                    table.append(row)
                    row = []
        elif char == "\r" and not (flags.get(0x2416) or row):
            if table:
                yield "table", table
                table = []
            paragraph = _clean_text("".join(buffer))
            buffer.clear()
            if paragraph:
                yield "paragraph", paragraph
        else:
            buffer.append(char)
    if table:
        yield "table", table
    paragraph = _clean_text("".join(buffer))
    if paragraph:
        yield "paragraph", paragraph


def _as_docx(blocks):
    root = ET.Element(WORD_NS + "document")
    body = ET.SubElement(root, WORD_NS + "body")
    page = ET.SubElement(body, WORD_NS + "sdt")

    def paragraph(parent, text):
        node = ET.SubElement(parent, WORD_NS + "p")
        run = ET.SubElement(node, WORD_NS + "r")
        ET.SubElement(run, WORD_NS + "t").text = text

    for kind, payload in blocks:
        if kind == "page":
            page = ET.SubElement(body, WORD_NS + "sdt")
        elif kind == "paragraph":
            paragraph(page, payload)
        else:
            table = ET.SubElement(page, WORD_NS + "tbl")
            for row in payload:
                tr = ET.SubElement(table, WORD_NS + "tr")
                for value in row:
                    cell = ET.SubElement(tr, WORD_NS + "tc")
                    for line in value.split("\n"):
                        paragraph(cell, line)
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", ET.tostring(root, encoding="utf-8"))
    return output.getvalue()


def doc_to_docx(file_bytes: bytes) -> bytes:
    """Build the internal XML representation from an unencrypted binary report."""
    if not file_bytes.startswith(OLE_SIGNATURE):
        raise ValueError("Expected a binary Word .doc report. Save RTF or HTML files as .docx before uploading.")
    if len(file_bytes) > MAX_STREAM:
        raise ValueError("Legacy Word report exceeds the import limit.")
    try:
        with olefile.OleFileIO(io.BytesIO(file_bytes)) as document:
            word = _stream(document, "WordDocument")
            if _u16(word, 0) != 0xA5EC or _u16(word, 2) not in SUPPORTED_VERSIONS:
                raise ValueError("Unsupported Word format. Save the report as .docx before uploading.")
            flags = _u16(word, 10)
            if flags & 0x8100:
                raise ValueError("Encrypted Word reports must be saved unencrypted before uploading.")
            table = _stream(document, "1Table" if flags & 0x0200 else "0Table")
            data = _stream(document, "Data") if document.exists("Data") else b""
            lw_start = 34 + 2 * _u16(word, 32)
            fc_count = lw_start + 2 + 4 * _u16(word, lw_start)
            story_counts = struct.unpack_from("<7I", word, lw_start + 2 + 12)

            def fib_section(stream, index):
                if index >= _u16(word, fc_count):
                    return b""
                offset, length = struct.unpack_from("<II", word, fc_count + 2 + index * 8)
                return _slice(stream, offset, length) if length else b""

            text, locations = _pieces(word, fib_section(table, FIB_CLX))
            main_length = story_counts[0]
            if not 0 < main_length <= len(text):
                raise ValueError("Invalid main story length in binary Word report.")
            props = _paragraphs(word, data, fib_section(table, FIB_PAPX), locations, text)
            sections = _textboxes(table, fib_section, text, sum(story_counts[:6]), story_counts[6])
            return _as_docx(_blocks(text, props, sections, 0, main_length))
    except (OSError, KeyError, IndexError, struct.error, UnicodeError) as err:
        raise ValueError("Invalid or incomplete binary Word report. Save it as .docx and retry.") from err
