"""Audit a locally authored MSI offline. No product registration, actions or installer UI."""

from __future__ import annotations

import argparse
import ctypes as c
import json
import os
import re
import sys
from ctypes import wintypes as w
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import windows_msi as author
from tools.package_inputs import MIB, clean_name, digest, new_folder, reparse
from tools.windows_integrity import INVENTORY


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def read_stream(package: Path, name: str, target: Path):
    """Use MsiOpenDatabaseW in read-only mode. Never invoke an MSI action."""
    check(name in ('payload.cab', 'Icon.Overlay.exe'), 'Unexpected MSI stream.')
    dll = c.WinDLL('msi')
    db, view, row = w.UINT(), w.UINT(), w.UINT()

    def call(function, *args):
        result = getattr(dll, function)(*args)
        if result:
            raise OSError(result, f'{function} returned {result}')

    query = f"SELECT Data FROM _Streams WHERE Name='{name}'"
    try:
        call('MsiOpenDatabaseW', str(package), None, c.byref(db))
        call('MsiDatabaseOpenViewW', db, query, c.byref(view))
        call('MsiViewExecute', view, 0)
        call('MsiViewFetch', view, c.byref(row))
        total = 0
        buffer = c.create_string_buffer(MIB)
        with target.open('xb') as output:
            while True:
                n = w.DWORD(len(buffer))
                call('MsiRecordReadStream', row, 1, buffer, c.byref(n))
                if n.value == 0:
                    break
                total += n.value
                check(total <= 512 * MIB, 'MSI stream too large.')
                output.write(buffer.raw[: n.value])
        check(total > 0, 'Empty stream.')
    finally:
        if row.value:
            dll.MsiCloseHandle(row)
        if view.value:
            dll.MsiViewClose(view)
            dll.MsiCloseHandle(view)
        if db.value:
            dll.MsiCloseHandle(db)


class CabinetMember(c.Structure):
    _fields_ = [
        ('name', w.LPCWSTR),
        ('size', w.DWORD),
        ('error', w.DWORD),
        ('date', w.WORD),
        ('time', w.WORD),
        ('attributes', w.WORD),
        ('destination', w.WCHAR * 260),
    ]


class Extraction(c.Structure):
    _fields_ = [('target', w.LPCWSTR), ('source', w.LPCWSTR), ('error', w.UINT), ('flags', w.DWORD)]


def extract(cabinet: Path, destination: Path, expected: dict[str, tuple[int, str]]):
    """Decline unknown, repeated or redirected members before supplying a local filename."""
    callback = c.WINFUNCTYPE(w.UINT, c.c_void_p, w.UINT, c.c_size_t, c.c_size_t)
    iterate = c.WinDLL('setupapi', use_last_error=True).SetupIterateCabinetW
    iterate.argtypes = (w.LPCWSTR, w.DWORD, callback, c.c_void_p)
    iterate.restype = w.BOOL
    chosen = set()
    sequence = iter(expected)
    finished = set()
    failure = []
    root = new_folder(destination)

    @callback
    def handle(context, event, first, second):
        try:
            if event == 0x10:  # SPFILENOTIFY_CABINETINFO
                return 0
            if event == 0x11:  # SPFILENOTIFY_FILEINCABINET
                info = CabinetMember.from_address(first)
                name = info.name
                check(
                    name in expected and name not in chosen and re.fullmatch('F[A-F0-9]{24}', name),
                    'Unrecognized cabinet member.',
                )
                check(info.size == expected[name][0], 'Cabinet size mismatch.')
                check(name == next(sequence, None), 'Cabinet order differs from File.Sequence.')
                path = root / name
                check(not os.path.lexists(path) and len(str(path)) < 260, 'Invalid extraction target.')
                chosen.add(name)
                info.destination = str(path)
                return 1  # FILEOP_DOIT
            if event == 0x13:  # SPFILENOTIFY_FILEEXTRACTED
                info = Extraction.from_address(first)
                check(info.error == 0, 'Cabinet read error.')
                path = Path(info.target)
                check(
                    path.parent == root and path.name in chosen and path.name not in finished,
                    'Unexpected extracted file.',
                )
                check(not reparse(path) and digest(path) == expected[path.name][1], 'Cabinet SHA-256 mismatch.')
                finished.add(path.name)
                return 0
            raise ValueError(f'Unexpected cabinet event {event}.')
        except Exception as exc:
            failure.append(str(exc))
            return 0 if event == 0x11 else 13  # FILEOP_ABORT or ERROR_INVALID_DATA

    result = iterate(str(cabinet), 0, handle, None)
    if failure:
        raise ValueError(failure[0])
    if not result:
        raise c.WinError(c.get_last_error())
    check(finished == chosen == set(expected), 'Cabinet does not contain every required file.')


def read_tables(path: Path):
    import _msi

    db = _msi.OpenDatabase(str(path), _msi.MSIDBOPEN_READONLY)

    def rows(table, fields='*'):
        check(re.fullmatch(r'[a-zA-Z_][a-zA-Z_0-9]*', table), 'Invalid table name.')
        view = db.OpenView(f'SELECT {fields} FROM {chr(96)}{table}{chr(96)}')
        try:
            view.Execute(None)
            result = []
            while record := view.Fetch():
                check(len(result) < 5000, 'MSI table too large.')
                result.append(tuple(record.GetString(i + 1) for i in range(record.GetFieldCount())))
            return result
        finally:
            view.Close()

    try:
        info = db.GetSummaryInformation(0)
        summary = {key: info.GetProperty(key) for key in (7, 9, 14, 15)}
        del info
        output = {}
        names = rows('_Tables', 'Name')
        check(('ListBox',) in names, 'Missing FilesInUse list table.')
        for (name,) in names:
            if name == '_Validation':
                continue
            records = rows(name, 'Name' if name == 'Icon' else '*')
            if records:
                output[name] = records
        streams = rows('_Streams', 'Name')
        check(
            {r[0] for r in streams} == {'payload.cab', 'Icon.Overlay.exe', '\x05SummaryInformation'},
            'Unexpected MSI stream list.',
        )
        return output, summary
    finally:
        db.Close()


def compare(tables: dict, expected: dict):
    """Compare complete row sets, including conditions, action order and UI arguments."""
    for name, data in expected.items():
        rows = [tuple('' if v is None else str(v) for v in row) for row in data]
        check(sorted(tables.get(name, [])) == sorted(rows), f'Unexpected {name} records.')


def check_policy(tables: dict, summary: dict, release: str, seal: str):
    check(
        summary[7] == b'x64;1033' and summary[14] == 500 and summary[15] == 10,
        'Unexpected bitness or privilege.',
    )
    allowed = set(
        """
        Property Directory File Component Registry RemoveFile Feature FeatureComponents Media Icon Shortcut
        Upgrade AppSearch RegLocator MsiFileHash Dialog Control ControlEvent EventMapping ActionText TextStyle
        InstallExecuteSequence InstallUISequence LaunchCondition AdminUISequence AdminExecuteSequence
        AdvtExecuteSequence
    """.split()
    )
    check(set(tables) == allowed, 'Unexpected or missing populated MSI tables.')
    compare(tables, author.properties(release, seal) | author.sequences() | author.ui_tables())
    check(
        tables['Feature']
        == [
            (
                'OfflineStudy',
                '',
                'Stockfish Overlay',
                'Offline study and authorized practice',
                '1',
                '1',
                '',
                '8',
            )
        ]
        and tables['Icon'] == [('Overlay.exe',)],
        'Expected a single local feature and icon.',
    )
    props = dict(tables['Property'])
    check('ALLUSERS' not in props and 'MSIINSTALLPERUSER' not in props, 'Unexpected installation context.')
    check(
        props.get('REBOOT') == 'ReallySuppress'
        and props.get('MSIRESTARTMANAGERCONTROL') == 'DisableShutdown'
        and props.get('PROMPTROLLBACKCOST') == 'F'
        and props.get('ErrorDialog') == 'SetupError'
        and props.get('INSTALLLEVEL') == '1',
        'Unexpected setup or recovery behavior.',
    )
    ver = props['ProductVersion']
    check(re.fullmatch(r'0\.99\.[1-9][0-9]{0,4}', ver), 'Unexpected installer version.')
    family = props['UpgradeCode']
    check(
        set(tables['Upgrade'])
        == {(family, '', ver, '', '0', '', 'SFO_PREVIOUS'), (family, ver, '', '', '258', '', 'SFO_CURRENT')},
        'Unsafe upgrade range.',
    )
    launch = {condition for condition, _ in tables['LaunchCondition']}
    check(
        {
            'ACTION <> "ADMIN"',
            'Installed OR (NOT RollbackDisabled AND NOT DISABLEROLLBACK)',
            'Installed OR NOT ALLUSERS',
            'Installed OR NOT SFO_CURRENT',
            'Installed OR (VersionNT64 AND SFO_BUILD >= 19041)',
        }
        == launch,
        'Missing launch restrictions.',
    )
    check(
        tables['AppSearch'] == [('SFO_BUILD', 'BuildNumber')]
        and tables['RegLocator']
        == [('BuildNumber', '2', r'SOFTWARE\Microsoft\Windows NT\CurrentVersion', 'CurrentBuildNumber', '18')],
        'Unexpected registry lookup.',
    )
    sequence = {action: int(ordinal) for action, _, ordinal in tables['InstallExecuteSequence']}
    check(
        sequence['FindRelatedProducts']
        < sequence['LaunchConditions']
        < sequence['InstallValidate']
        < sequence['InstallInitialize']
        < sequence['RemoveExistingProducts']
        < sequence['ProcessComponents']
        < sequence['RemoveFiles']
        < sequence['InstallFiles']
        < sequence['InstallFinalize'],
        'Unsafe execution or rollback order.',
    )
    check(
        next(cond for action, cond, _ in tables['InstallExecuteSequence'] if action == 'RemoveExistingProducts')
        == 'SFO_PREVIOUS AND NOT Installed',
        'Upgrade removal must be conditional.',
    )
    check(
        set(sequence)
        == set(
            """
        FindRelatedProducts AppSearch LaunchConditions CostInitialize FileCost CostFinalize InstallValidate
        InstallInitialize RemoveExistingProducts ProcessComponents UnpublishFeatures RemoveRegistryValues
        RemoveShortcuts RemoveFiles RemoveFolders InstallFiles CreateShortcuts WriteRegistryValues RegisterUser
        RegisterProduct PublishFeatures PublishProduct InstallFinalize
    """.split()
        ),
        'Unexpected installer action.',
    )
    dialogs = {row[0] for row in tables['Dialog']}
    controls = {(row[0], row[1]) for row in tables['Control']}
    check(
        {'SetupError', 'FilesInUse', 'ConfirmRemove', 'ConfirmRepair', 'ConfirmCancel'} <= dialogs,
        'Missing recovery path.',
    )
    for dialog in tables['Dialog']:
        for field in dialog[7:10]:
            check(not field or (dialog[0], field) in controls, 'Broken dialog navigation.')
    for dialog, button, event, value, _, _ in tables['ControlEvent']:
        check(
            (dialog, button) in controls
            and (
                event == 'NewDialog'
                and value in dialogs
                or event == 'SpawnDialog'
                and (dialog, value) == ('Progress', 'ConfirmCancel')
                or event == 'EndDialog'
                and (
                    value in ('Return', 'Exit')
                    or dialog == 'SetupError'
                    and value
                    in (
                        'ErrorOk',
                        'ErrorAbort',
                        'ErrorCancel',
                        'ErrorNo',
                        'ErrorYes',
                        'ErrorRetry',
                        'ErrorIgnore',
                    )
                    or dialog == 'FilesInUse'
                    and value in ('Retry', 'Ignore')
                )
                or (dialog, button, event)
                in (('ConfirmRemove', 'Remove', 'Remove'), ('ConfirmRepair', 'Repair', 'Reinstall'))
                and value == 'ALL'
                or (dialog, button, event, value) == ('ConfirmRepair', 'Repair', 'ReinstallMode', 'amus')
            ),
            'Unexpected control event.',
        )


def map_files(tables: dict, payload: Path, files: dict):
    dirs = {name: (parent, label) for name, parent, label in tables['Directory']}
    roots = {
        'TARGETDIR': ('', 'SourceDir'),
        'LocalAppDataFolder': ('TARGETDIR', '.'),
        'ProgramMenuFolder': ('TARGETDIR', '.'),
        'OverlayFolder': ('LocalAppDataFolder', 'SFOBOARD|Stockfish Overlay'),
    }
    check(
        len(dirs) == len(tables['Directory']) and all(dirs.get(k) == v for k, v in roots.items()),
        'Unexpected installation directories.',
    )
    private = set(dirs).difference(roots) | {'OverlayFolder'}

    def relative(folder):
        parts = []
        seen = set()
        while folder != 'OverlayFolder':
            check(folder in private and folder not in seen, 'File outside the application.')
            seen.add(folder)
            folder, label = dirs[folder]
            part = label.split('|')[-1]
            check('/' not in clean_name(part), 'Unexpected subdirectory.')
            parts.append(part)
        return '/'.join(reversed(parts))

    aliases = set()

    def reserve(parent, label):
        for entry in label.split('|'):
            check('/' not in clean_name(entry), 'Unsafe package alias.')
            slot = parent, entry.casefold()
            check(slot not in aliases, 'Duplicate sibling name or alias.')
            aliases.add(slot)

    owner = author.key('C', 'Stockfish Overlay.exe')
    compare(tables, {'RemoveFile': [('Empty' + folder, owner, None, folder, 2) for folder in private]})
    used_folders = {parent.as_posix() for name in files for parent in PurePosixPath(name).parents}
    used_folders.discard('.')
    check({relative(folder) for folder in private} == used_folders | {''}, 'Unexpected folder scope.')
    for folder, parent, label in tables['Directory']:
        if folder in private:
            reserve(parent, label)
            path = relative(folder)
            check(
                (not path and label == 'SFOBOARD|Stockfish Overlay')
                or (path and folder == author.key('D', path) and label == author.short_name('D', path)),
                'Wrong folder or alias.',
            )
    components = {
        c: (folder, path, identity)
        for c, identity, folder, attrs, cond, path in tables['Component']
        if attrs == '260' and not cond
    }
    registry = {
        r: (name, data, c)
        for r, root, key, name, data, c in tables['Registry']
        if root == '1' and key == r'Software\OverlayLab\StockfishOverlayInstaller\Files'
    }
    check(
        len(components)
        == len(tables['Component'])
        == len(registry)
        == len(tables['Registry'])
        == len(files)
        == len(tables['File']),
        'Component or registry scope mismatch.',
    )
    compare(tables, {'FeatureComponents': [('OfflineStudy', c) for c in components]})
    hashes = []
    by_id = {}
    seen = set()
    ordered = sorted(files)
    for i, row in enumerate(sorted(tables['File'], key=lambda item: int(item[7])), 1):
        file_id, component, label, size, ver, language, attrs, seq = row
        check(file_id not in by_id and re.fullmatch('F[A-F0-9]{24}', file_id), 'Bad cabinet name.')
        check(component in components, 'Unknown component.')
        folder, marker, identity = components[component]
        check(marker in registry, 'Missing registry entry.')
        reserve(folder, label)
        check(registry[marker] == (component, '[#' + file_id + ']', component), 'Registry key path mismatch.')
        name = label.split('|')[-1]
        check('/' not in clean_name(name), 'Invalid filename.')
        rel = '/'.join(filter(None, [relative(folder), name]))
        check(
            rel in files and rel not in seen and (payload / rel).stat().st_size == int(size),
            'MSI file mismatch.',
        )
        check(
            seq == str(i)
            and ordered[i - 1] == rel
            and attrs == '512'
            and file_id == author.key('F', rel)
            and component == author.key('C', rel)
            and identity == author.guid('component/' + rel.casefold())
            and marker == author.key('R', rel)
            and label == author.short_name('F', rel),
            'File sequence, alias or component identity mismatch.',
        )
        expected_version, expected_language, parts = author.file_details(payload / rel)
        check(
            ver == (expected_version or '') and language == (expected_language or ''),
            'Version or file language mismatch.',
        )
        if parts:
            hashes.append((file_id, 0, *parts))
        seen.add(rel)
        by_id[file_id] = (int(size), files[rel])
    check('Stockfish Overlay.exe' in seen and seen == set(files), 'Incomplete cabinet inventory.')
    compare(tables, {'MsiFileHash': hashes})
    check(
        tables['Media'] == [('1', str(len(files)), '', '#payload.cab', '', '')], 'External installation media.'
    )
    check(
        tables['Shortcut']
        == [
            (
                'OfflineStudyShortcut',
                'ProgramMenuFolder',
                'SFOBOARD|Stockfish Overlay',
                owner,
                '[#' + author.key('F', 'Stockfish Overlay.exe') + ']',
                '',
                'Study a chess position offline',
                '',
                'Overlay.exe',
                '0',
                '1',
                'OverlayFolder',
            )
        ],
        'Unexpected shortcut target or arguments.',
    )
    return by_id


def audit(bundle: Path, installer: Path, work: Path):
    root = new_folder(work)
    payload, report, files = author.read_build(bundle)
    author.check_pair(bundle, report, files)
    release = report['diagnostic']['version']
    manifest = json.loads((installer / 'installer.json').read_text(encoding='utf-8'))
    package_name = clean_name(manifest['file'])
    check(package_name == f'Stockfish-Overlay-{release}-windows-x64.msi', 'Unexpected installer name.')
    path = installer / package_name
    check(
        not reparse(path) and digest(path) == manifest['sha256'] and path.stat().st_size == manifest['size'],
        'Installer mismatch.',
    )
    check(
        files[INVENTORY] == manifest['inventory']
        and len(files) == manifest['files']
        and report['revision'] == manifest['revision']
        and release == manifest['version']
        and author.version_number(release) == manifest['product_version']
        and author.author_recipe() == manifest['author_recipe']
        and author.guid('package/' + files[INVENTORY] + '/' + manifest['author_recipe']) == manifest['package'],
        'Wrong portable input.',
    )
    tables, summary = read_tables(path)
    check_policy(tables, summary, release, files[INVENTORY])
    check(summary[9].decode('ascii') == manifest['package'], 'Wrong package code.')
    expected = map_files(tables, payload, files)
    with (root / 'tables.json').open('x', encoding='utf-8') as output:
        json.dump(tables, output, indent=2, sort_keys=True)
    read_stream(path, 'Icon.Overlay.exe', root / 'icon.bin')
    check(digest(root / 'icon.bin') == files['Stockfish Overlay.exe'], 'Icon stream mismatch.')
    cabinet = root / 'embedded.cab'
    read_stream(path, 'payload.cab', cabinet)
    check(digest(cabinet) == manifest['cabinet'], 'Embedded cabinet mismatch.')
    extract(cabinet, root / 'files', expected)
    check(digest(path) == manifest['sha256'], 'MSI changed during verification.')
    check(author.read_build(bundle)[1:] == (report, files), 'Portable input changed during verification.')
    evidence = dict(
        package=manifest['sha256'],
        revision=report['revision'],
        author_recipe=manifest['author_recipe'],
        inventory=files['SHA256SUMS'],
        members=len(expected),
        registry=len(tables['Registry']),
        empty_folders=len(tables['RemoveFile']),
        versioned=len(expected) - len(tables['MsiFileHash']),
        tables=len(tables),
        installation='not run',
    )
    with (root / 'verified.json').open('x', encoding='utf-8') as output:
        json.dump(evidence, output, indent=2, sort_keys=True)
    print(json.dumps(evidence, sort_keys=True))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', required=True, type=Path)
    parser.add_argument('--installer', required=True, type=Path)
    parser.add_argument('--work', required=True, type=Path)
    args = parser.parse_args()
    audit(args.bundle.resolve(strict=True), args.installer.resolve(strict=True), args.work)
