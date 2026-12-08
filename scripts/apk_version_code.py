#!/usr/bin/env python3
"""The versionCode inside an APK, read from the APK's own manifest - not from its file name.

Owner 2026-12-08 (parent): `versionCode` is the number the launcher compares with the build it has installed, so a
wrong one is an update that will not install over the old build. The updater's manifest (`update.json`) was checked
against the arithmetic of its own `versionName` (0.1.45 -> 145), and that is a convention, not the number in the
package. This reads the number the package actually carries.

`AndroidManifest.xml` inside an APK is Android binary XML: a string pool followed by element chunks whose attributes
carry typed values. This reads that format directly, so it stays standard library. It reads one element - the root
`manifest` - and two attributes: `versionCode` (an int) and `versionName` (a string).

It raises `ApkError` rather than guessing. An APK whose manifest cannot be parsed is a fact to report, not a value to
invent: a caller that treats a parse failure as "no versionCode" would pass an updater that installs nothing.
"""
import struct
import sys
import zipfile

RES_STRING_POOL = 0x0001
RES_XML_START_ELEMENT = 0x0102
UTF8_FLAG = 0x100
TYPE_STRING = 0x03
TYPE_INT_DEC = 0x10
TYPE_INT_HEX = 0x11


class ApkError(Exception):
    """The APK's manifest could not be read. Never a pass."""


def _string_pool(data, off):
    """The chunk's strings, or [] when the chunk is not a string pool."""
    _type, header_size, size = struct.unpack_from('<HHI', data, off)
    if _type != RES_STRING_POOL:
        raise ApkError('expected a string pool at %d, found chunk type 0x%04x' % (off, _type))
    count, _styles, flags, strings_start = struct.unpack_from('<IIII', data, off + 8)
    utf8 = bool(flags & UTF8_FLAG)
    offsets = struct.unpack_from('<%dI' % count, data, off + header_size)
    out = []
    for rel in offsets:
        p = off + strings_start + rel
        if utf8:
            # utf8 flag: two lengths (chars, then bytes), each one byte or two
            def _len(q):
                n = data[q]
                return (n, q + 1) if n < 0x80 else (((n & 0x7f) << 8) | data[q + 1], q + 2)
            _chars, p = _len(p)
            nbytes, p = _len(p)
            out.append(data[p:p + nbytes].decode('utf-8', 'replace'))
        else:
            n = struct.unpack_from('<H', data, p)[0]
            p += 2
            if n & 0x8000:
                n = ((n & 0x7fff) << 16) | struct.unpack_from('<H', data, p)[0]
                p += 2
            out.append(data[p:p + n * 2].decode('utf-16-le', 'replace'))
    return out


def read_manifest(apk_path):
    """(versionCode, versionName) from the APK at this path. Raises ApkError."""
    try:
        with open(apk_path, 'rb') as fh:
            return read_manifest_bytes(fh.read())
    except OSError as exc:
        raise ApkError('cannot read %s: %s' % (apk_path, str(exc)[:120]))


def read_manifest_bytes(apk_bytes):
    """(versionCode, versionName) from the bytes of an APK file. Raises ApkError."""
    import io
    try:
        with zipfile.ZipFile(io.BytesIO(apk_bytes)) as z:
            return parse_manifest(z.read('AndroidManifest.xml'))
    except (KeyError, zipfile.BadZipFile, OSError) as exc:
        raise ApkError('not an APK with an AndroidManifest.xml: %s' % str(exc)[:120])


def parse_manifest(data):
    """(versionCode, versionName) from the bytes of an AndroidManifest.xml. Raises ApkError."""
    if len(data) < 8:
        raise ApkError('AndroidManifest.xml is %d bytes, too short to be binary XML' % len(data))
    _type, header_size, total = struct.unpack_from('<HHI', data, 0)
    if header_size != 8 or total != len(data):
        raise ApkError('AndroidManifest.xml is not binary XML (header %d, declared %d, actual %d bytes)'
                       % (header_size, total, len(data)))
    strings, off = [], header_size
    while off + 8 <= len(data):
        chunk_type, chunk_header, chunk_size = struct.unpack_from('<HHI', data, off)
        if chunk_size < 8 or off + chunk_size > len(data):
            raise ApkError('chunk at %d claims %d bytes and the file has %d' % (off, chunk_size, len(data) - off))
        if chunk_type == RES_STRING_POOL and not strings:
            strings = _string_pool(data, off)
        elif chunk_type == RES_XML_START_ELEMENT:
            # node header (16) then: ns, name, attributeStart, attributeSize, attributeCount, ...
            name_idx = struct.unpack_from('<I', data, off + 20)[0]
            if name_idx < len(strings) and strings[name_idx] == 'manifest':
                return _attributes(data, off, strings)
        off += chunk_size
    raise ApkError('AndroidManifest.xml has no <manifest> element')


def _attributes(data, off, strings):
    attr_start, attr_size, attr_count = struct.unpack_from('<HHH', data, off + 24)
    base = off + 16 + attr_start
    found = {}
    for i in range(attr_count):
        p = base + i * attr_size
        _ns, name_idx, raw_idx, _size, _res0, dtype, value = struct.unpack_from('<IIIHBBI', data, p)
        name = strings[name_idx] if name_idx < len(strings) else ''
        if name == 'versionCode':
            if dtype not in (TYPE_INT_DEC, TYPE_INT_HEX):
                raise ApkError('versionCode is not an integer (type 0x%02x)' % dtype)
            found['versionCode'] = value
        elif name == 'versionName':
            if dtype == TYPE_STRING and value < len(strings):
                found['versionName'] = strings[value]
            elif raw_idx < len(strings):
                found['versionName'] = strings[raw_idx]
    if 'versionCode' not in found:
        raise ApkError('<manifest> carries no versionCode attribute')
    return found['versionCode'], found.get('versionName')


if __name__ == '__main__':
    try:
        code, name = read_manifest(sys.argv[1])
    except ApkError as exc:
        print('apk manifest: %s' % exc)
        sys.exit(2)
    print('%s: versionCode %d, versionName %s' % (sys.argv[1], code, name))
