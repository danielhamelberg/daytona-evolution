#!/usr/bin/env python3
"""Read-only local Daytona USA 2 search by archive signatures and ROM CRCs.

Lists archive members without extracting them. Does not read browser databases,
change permissions, mount drives, or download files. Only matches and aggregate
search counts are included in the report.
"""
import argparse
import gzip
import json
import re
import stat
import subprocess
import tarfile
import time
import xml.etree.ElementTree as ET
import zipfile
import zlib
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def definitions():
    xml = (ROOT / 'vendor/Keisho/data/games.xml').read_text()
    # Pugixml accepts the upstream comments' double hyphens; ElementTree does not.
    xml = re.sub(r'<!--.*?-->', '', xml, flags=re.S)
    names, crcs = {}, {}
    for game in ET.fromstring(xml).findall('game'):
        if game.get('name') not in ('daytona2', 'dayto2pe'):
            continue
        for region in game.findall('./roms/region'):
            for f in region.findall('file'):
                record = {'game': game.get('name'), 'region': region.get('name'),
                          'rom': f.get('name')}
                names.setdefault(f.get('name').lower(), []).append(record)
                crcs.setdefault(int(f.get('crc'), 0), []).append(record)
    return names, crcs

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', action='append', type=Path)
    p.add_argument('--out', type=Path, default=ROOT / 'evidence/deep-rom-search.json')
    args = p.parse_args()
    roots = args.root or [Path.home(), Path.home().parent / 'Shared', Path('/Applications'),
                         Path('/Library'), Path('/opt'), Path('/private/tmp'), Path('/private/var/tmp')]
    names, crcs = definitions()
    started = time.monotonic()
    report = {'target': 'Daytona USA 2 (daytona2 and dayto2pe)',
              'roots': [str(p) for p in roots], 'method': 'Metadata enumeration, archive magic/member CRCs, and CRC of plausible loose ROM binaries',
              'matches': [], 'read_errors': [], 'counts': {}, 'limitations': [], 'elapsed_seconds': 0}
    counts = Counter()
    command = ['rg', '--files', '--hidden', '--no-ignore', '--null', *map(str, roots),
               '-g', '!**/.git/**', '-g', '!**/node_modules/**',
               '-g', '!**/.ssh/**', '-g', '!**/.gnupg/**', '-g', '!**/Keychains/**',
               '-g', '!' + str(ROOT) + '/**']
    r = subprocess.run(command, capture_output=True, timeout=120)
    errors = r.stderr.decode(errors='replace').splitlines()
    report['enumeration_exit_status'] = r.returncode
    report['enumeration_error_categories'] = dict(Counter(line.rsplit(': ', 1)[-1] for line in errors))
    protected = [line.split(': ', 2)[1] for line in errors if 'Operation not permitted' in line]
    report['relevant_unreadable_locations'] = [p for p in protected if any(x in p.lower() for x in ('trash', 'clouddocs', 'icloud', 'rom', 'game'))]
    report['limitations'].append('macOS-protected and root-only locations cannot be searched with the current process permissions')
    report['mounted_volumes'] = [p.name for p in Path('/Volumes').iterdir()]
    paths = [Path(p.decode(errors='surrogateescape')) for p in r.stdout.split(b'\0') if p]
    counts['enumerated_files'] = len(paths)
    print(f'Enumerated {len(paths)} files; inspecting archive signatures and ROM candidates.', flush=True)

    def named(member):
        base = Path(member).name.lower()
        return base in names or bool(re.search(r'dayto(?:na2|2pe).*\.(?:zip|7z|rar)$', base))

    def add(path, method, members):
        if members:
            report['matches'].append({'path': str(path), 'method': method, 'members': members})
            print(f'Candidate found: {path}', flush=True)

    for index, path in enumerate(paths):
        try:
            st = path.lstat()
            if not stat.S_ISREG(st.st_mode):
                continue
            # Tiny files cannot contain a usable full Model 3 set. Named ROMs
            # and normal archives are still examined regardless of file size.
            if st.st_size < 65536 and path.name.lower() not in names and path.suffix.lower() not in ('.zip', '.7z', '.rar', '.tar', '.tgz'):
                continue
            with path.open('rb') as stream:
                magic = stream.read(512)
            counts['signature_checks'] += 1
            if magic.startswith((b'PK\x03\x04', b'PK\x05\x06', b'PK\x07\x08')) or path.suffix.lower() == '.zip':
                try:
                    with zipfile.ZipFile(path) as archive:
                        counts['zip_archives'] += 1
                        members = archive.infolist()
                        counts['zip_members'] += len(members)
                        found = []
                        for member in members:
                            if member.CRC in crcs:
                                # Verify the member's real CRC; central directory alone is indirect evidence.
                                if member.file_size <= 16 * 1024 * 1024:
                                    data = archive.read(member)
                                    if zlib.crc32(data) == member.CRC:
                                        found.append({'member': member.filename, 'crc_verified': True,
                                                      'definitions': crcs[member.CRC]})
                            elif named(member.filename):
                                found.append({'member': member.filename, 'name_match_only': True})
                        add(path, 'ZIP member names and verified native ROM CRCs', found)
                except (zipfile.BadZipFile, RuntimeError, NotImplementedError):
                    counts['unreadable_zip_archives'] += 1
            elif magic.startswith((b'7z\xbc\xaf\x27\x1c', b'Rar!\x1a\x07')):
                counts['7z_rar_archives'] += 1
                listing = subprocess.run(['/usr/bin/bsdtar', '-tf', str(path)], stdin=subprocess.DEVNULL,
                                         capture_output=True, text=True, timeout=30)
                if listing.returncode == 0:
                    add(path, '7z/RAR member names', [{'member': m, 'name_match_only': True}
                                                    for m in listing.stdout.splitlines() if named(m)])
                else:
                    counts['unreadable_7z_rar_archives'] += 1
            else:
                first = magic
                if magic.startswith(b'\x1f\x8b'):
                    counts['gzip_headers'] += 1
                    with gzip.open(path, 'rb') as stream:
                        first = stream.read(512)
                is_tar = False
                try:
                    if len(first) == 512:
                        tarfile.TarInfo.frombuf(first, 'utf-8', 'surrogateescape')
                        is_tar = True
                except tarfile.HeaderError:
                    pass
                if is_tar:
                    counts['tar_archives'] += 1
                    found = []
                    with tarfile.open(path, 'r|*') as archive:
                        for member in archive:
                            counts['tar_members'] += 1
                            if named(member.name):
                                found.append({'member': member.name, 'name_match_only': True})
                    add(path, 'TAR member names (including compressed TAR)', found)
                elif path.name.lower() in names or (st.st_size in (524288, 1048576, 2097152, 4194304, 8388608, 16777216)
                        and not magic.startswith((b'\xcf\xfa\xed\xfe', b'\xca\xfe\xba\xbe', b'\x7fELF', b'GGUF', b'\x89PNG', b'\xff\xd8', b'SQLite', b'%PDF', b'RIFF'))):
                    counts['loose_rom_crc_checks'] += 1
                    crc = 0
                    with path.open('rb') as stream:
                        while block := stream.read(1024 * 1024):
                            crc = zlib.crc32(block, crc)
                    if crc in crcs:
                        add(path, 'Loose binary verified native ROM CRC', [{'crc_verified': True, 'definitions': crcs[crc]}])
        except (OSError, EOFError, tarfile.TarError, subprocess.TimeoutExpired) as exc:
            counts['file_or_archive_read_errors'] += 1
            report['read_errors'].append({'path': str(path), 'error': type(exc).__name__, 'reason': str(exc)})
        if index % 25000 == 0:
            print(f'Inspected metadata for {index}/{len(paths)} files; {len(report["matches"])} matches.', flush=True)
    report['counts'] = dict(counts)
    report['elapsed_seconds'] = round(time.monotonic() - started, 2)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({'counts': report['counts'], 'matches': report['matches'],
                      'elapsed_seconds': report['elapsed_seconds'], 'report': str(args.out)}, indent=2))

if __name__ == '__main__':
    main()
