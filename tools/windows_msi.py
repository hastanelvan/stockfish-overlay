"""Author a local per-user Windows Installer database. Never start Windows Installer."""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import re
import shutil
import struct
import sys
import time
import uuid
from ctypes import wintypes
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.package_inputs import clean_name, digest, new_folder
from tools.windows_integrity import INVENTORY, verify_tree
from tools.windows_sources import check_pair
from tools.windows_vision import short_path

TITLE = 'Stockfish Overlay'
EXE = TITLE + '.exe'
PRODUCER = 'Stockfish Overlay contributors'
ROOT_KEY = r'Software\OverlayLab\StockfishOverlayInstaller\Files'
NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, 'https://github.com/hastanelvan/stockfish-overlay/windows-x64/user')
CABINET = 'payload.cab'
FEATURE = 'OfflineStudy'
ICON = 'Overlay.exe'
REQUIRED = {
    'runtime/python.exe',
    'runtime/pythonw.exe',
    'runtime/python315._pth',
    'runtime/python315.dll',
    'runtime/concrt140.dll',
    'runtime/qt.conf',
    'licenses/native/numpy.json',
    'licenses/native/opencv.json',
    'licenses/native/qt.json',
    'licenses/numpy.txt',
    'licenses/libf2c.txt',
    'licenses/cython.txt',
    'licenses/qt/GPL-3.0-only.txt',
    'licenses/qt/LGPL-3.0-only.txt',
    'engine/Copying.txt',
    'engine/stockfish.exe',
    'app/desktop_start.py',
    'THIRD_PARTY_NOTICES.md',
    'README.txt',
    'LICENSE',
    'REVISION',
    INVENTORY,
    EXE,
}


def guid(key: str) -> str:
    return '{' + str(uuid.uuid5(NAMESPACE, key)).upper() + '}'


def key(prefix: str, path: str) -> str:
    return prefix + hashlib.sha256(path.casefold().encode('utf-8')).hexdigest()[:24].upper()


def short_name(prefix: str, path: str) -> str:
    # Windows Installer requires a stable 8.3 name and supports a long alternative.
    name = PurePosixPath(path).name
    suffix = PurePosixPath(name).suffix[1:].upper()
    extension = '.' + suffix[:3] if re.fullmatch('[A-Z0-9]+', suffix) else ''
    return key(prefix, path)[:8] + extension + '|' + name


def version_number(release: str) -> str:
    """Leave 1.0.0 above every internal 1.0.0 prerelease in Windows Installer."""
    if release == '1.0.0':
        return release
    match = re.fullmatch(r'1\.0\.0-rc\.([1-9][0-9]{0,4})', release)
    if not match or int(match[1]) > 65535:
        raise ValueError('Review Windows Installer version ordering for this release.')
    return f'0.99.{match[1]}'


def author_recipe():
    return hashlib.sha256(Path(__file__).read_text(encoding='utf-8').encode('utf-8')).hexdigest()


def read_build(build: Path):
    report = json.loads((build / 'review.json').read_text(encoding='utf-8'))
    diagnostic = report.get('diagnostic')
    payload = build / 'portable'
    files = verify_tree(payload)
    revision = (payload / 'REVISION').read_text(encoding='ascii').strip()
    if (
        not REQUIRED.issubset(files)
        or not re.fullmatch('[0-9a-f]{40}', revision)
        or revision != report['revision']
        or report['payload_files'] != len(files)
        or report['inventory'] != files[INVENTORY]
        or report['launcher'] != files[EXE]
        or report['engine'] != files['engine/stockfish.exe']
        or not isinstance(diagnostic, dict)
        or diagnostic.get('child_exit') != 0
        or diagnostic.get('app_local_crt') != 6
        or diagnostic.get('sha256_provider') != 'Windows CNG'
        or diagnostic.get('profile') != 'round-trip'
    ):
        raise ValueError('The reviewed inventory and payload disagree.')
    return payload, report, files


def file_details(path: Path):
    """Use Windows Installer's own version and file metadata conventions."""
    msi = ctypes.WinDLL('msi')
    version = ctypes.create_unicode_buffer(128)
    lang = ctypes.create_unicode_buffer(128)
    vsize, lsize = wintypes.DWORD(len(version)), wintypes.DWORD(len(lang))
    ptr = ctypes.POINTER(wintypes.DWORD)
    get_version = msi.MsiGetFileVersionW
    get_version.restype = wintypes.UINT
    get_version.argtypes = (wintypes.LPCWSTR, wintypes.LPWSTR, ptr, wintypes.LPWSTR, ptr)
    code = get_version(str(path), version, ctypes.byref(vsize), lang, ctypes.byref(lsize))
    if code == 0:
        return version.value, lang.value or None, None
    if code != 1006:  # ERROR_FILE_INVALID indicates an unversioned file.
        raise ctypes.WinError(code)
    # MSI's file metadata supports repairs. The independent SHA-256 inventory
    # is still checked before packaging and after extracting the cabinet.
    get_hash = msi.MsiGetFileHashW
    get_hash.restype = wintypes.UINT
    get_hash.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, ptr)
    record = (wintypes.DWORD * 5)()
    record[0] = ctypes.sizeof(record)
    code = get_hash(str(path), 0, record)
    if code != 0:
        raise ctypes.WinError(code)
    return None, None, tuple(ctypes.c_int32(n).value for n in record[1:])


def properties(release, seal):
    version = version_number(release)
    upgrade = guid('upgrade')
    identity = guid('product/' + release + '/' + seal)
    props = {
        'ProductName': TITLE + ' ' + release,
        'ProductCode': identity,
        'ProductVersion': version,
        'ProductLanguage': '1033',
        'UpgradeCode': upgrade,
        'Manufacturer': PRODUCER,
        'ARPPRODUCTICON': ICON,
        'ARPHELPLINK': 'https://github.com/hastanelvan/stockfish-overlay',
        'ARPCOMMENTS': 'Offline chess study and authorized practice.',
        'INSTALLLEVEL': '1',
        'SecureCustomProperties': 'SFO_PREVIOUS;SFO_CURRENT',
        'MSIRESTARTMANAGERCONTROL': 'DisableShutdown',
        'REBOOT': 'ReallySuppress',
        'PROMPTROLLBACKCOST': 'F',
        'DefaultUIFont': 'Normal',
        'ErrorDialog': 'SetupError',
    }
    return {
        'Property': list(props.items()),
        'Upgrade': [
            (upgrade, None, version, None, 0, None, 'SFO_PREVIOUS'),
            (upgrade, version, None, None, 258, None, 'SFO_CURRENT'),
        ],
        'RegLocator': [
            ('BuildNumber', 2, r'SOFTWARE\Microsoft\Windows NT\CurrentVersion', 'CurrentBuildNumber', 18)
        ],
        'AppSearch': [('SFO_BUILD', 'BuildNumber')],
        'LaunchCondition': [
            ('ACTION <> "ADMIN"', 'Use the portable ZIP to extract a standalone copy.'),
            (
                'Installed OR (NOT RollbackDisabled AND NOT DISABLEROLLBACK)',
                'Setup needs rollback protection to install or upgrade this application.',
            ),
            ('Installed OR NOT ALLUSERS', 'This is a per-user package. Run as the current user.'),
            (
                'Installed OR (VersionNT64 AND SFO_BUILD >= 19041)',
                'Windows 10 build 19041 or newer, x64, is required.',
            ),
            (
                'Installed OR NOT SFO_CURRENT',
                'This or a newer build is already installed. Remove it before installing this build.',
            ),
        ],
    }


def payload_tables(payload: Path, files, release):
    tables = properties(release, files[INVENTORY])
    tables.update(
        {
            'Directory': [
                ('TARGETDIR', None, 'SourceDir'),
                ('LocalAppDataFolder', 'TARGETDIR', '.'),
                ('ProgramMenuFolder', 'TARGETDIR', '.'),
                ('OverlayFolder', 'LocalAppDataFolder', 'SFOBOARD|' + TITLE),
            ],
            'Feature': [(FEATURE, None, TITLE, 'Offline study and authorized practice', 1, 1, None, 8)],
            'Media': [(1, len(files), None, '#' + CABINET, None, None)],
            'File': [],
            'MsiFileHash': [],
            'Component': [],
            'FeatureComponents': [],
            'Registry': [],
            'RemoveFile': [],
        }
    )
    folders = {'.': 'OverlayFolder'}
    aliases = set()
    units = set()

    def reserve(parent, label):
        for entry in label.split('|'):
            slot = parent, entry.casefold()
            if slot in aliases:
                raise ValueError('Duplicate sibling name or short alias.')
            aliases.add(slot)

    for sequence, name in enumerate(sorted(files), 1):
        clean_name(name)
        if not name.isascii() or re.search(r'[$\[\];|]', name) or len(name) > 150:
            raise ValueError(f'Review filename for Windows Installer: {name!r}')
        path = PurePosixPath(name)
        for ancestor in reversed(path.parents):
            folder = ancestor.as_posix()
            if folder not in folders:
                folders[folder] = key('D', folder)
                parent = folders[ancestor.parent.as_posix()]
                alias = short_name('D', folder)
                reserve(parent, alias)
                tables['Directory'].append((folders[folder], parent, alias))
        location = folders[path.parent.as_posix()]
        f, c, r = key('F', name), key('C', name), key('R', name)
        alias = short_name('F', name)
        if c in units:
            raise ValueError('Duplicate package identifier.')
        units.add(c)
        reserve(location, alias)
        version, language, parts = file_details(payload / name)
        tables['File'].append(
            (f, c, alias, (payload / name).stat().st_size, version, language, 0x200, sequence)
        )
        if parts:
            tables['MsiFileHash'].append((f, 0, *parts))
        # ICE38 and ICE43 require per-user registry key paths. No write to
        # the user's study settings, game history, file associations or PATH.
        tables['Component'].append((c, guid('component/' + name.casefold()), location, 0x104, None, r))
        tables['FeatureComponents'].append((FEATURE, c))
        tables['Registry'].append((r, 1, ROOT_KEY, c, '[#' + f + ']', c))
    owner = key('C', EXE)
    tables['Shortcut'] = [
        (
            'OfflineStudyShortcut',
            'ProgramMenuFolder',
            'SFOBOARD|' + TITLE,
            owner,
            '[#' + key('F', EXE) + ']',
            None,
            'Study a chess position offline',
            None,
            ICON,
            0,
            1,
            'OverlayFolder',
        )
    ]
    # A null FileName removes only an empty application-owned directory.
    tables['RemoveFile'] = [('Empty' + folder, owner, None, folder, 2) for folder in folders.values()]
    return tables


def normalize_storage_time(path: Path):
    """Normalize the root timestamp of this freshly authored, unsigned MSI only.

    MS-CFB 2.6.1 and 2.6.2 allow zero here. Check the header, root record and
    Windows Installer database class before modifying these eight bytes.
    """
    with path.open('r+b') as database:
        header = database.read(512)
        if len(header) != 512 or header[:8] != bytes.fromhex('d0cf11e0a1b11ae1'):
            raise ValueError('Invalid compound-file header.')
        shift = struct.unpack_from('<H', header, 30)[0]
        sector = struct.unpack_from('<I', header, 48)[0]
        if shift not in (9, 12):
            raise ValueError('Unexpected compound-file sector size.')
        offset = (sector + 1) << shift
        database.seek(offset)
        entry = database.read(128)
        if (
            len(entry) != 128
            or entry[:22] != 'Root Entry\0'.encode('utf-16le')
            or entry[66] != 5
            or entry[80:96] != uuid.UUID('000c1084-0000-0000-c000-000000000046').bytes_le
        ):
            raise ValueError('Expected an unsigned Windows Installer database root.')
        database.seek(offset + 108)
        database.write(bytes(8))
        database.flush()
        os.fsync(database.fileno())


def ui_tables():
    """Stock Windows Installer controls with keyboard navigation and cancel."""
    dialogs, controls, events = [], [], []

    def page(name, title, body, buttons, *, progress=False, compact=False, default=None):
        first = buttons[0][0]
        cancel = buttons[-1][0]
        dialogs.append(
            (
                name,
                50,
                50,
                370,
                192,
                5 if progress else 7,
                '[ProductName]',
                first,
                None if progress else default or first,
                cancel,
            )
        )
        controls.extend(
            [
                (name, 'Heading', 'Text', 18, 15, 334, 25, 3, None, '{\\Heading}' + title, None, None),
                (name, 'Details', 'Text', 18, 45, 334, 35 if compact else 92, 3, None, body, None, None),
                (name, 'Divider', 'Line', 0, 148, 370, 1, 1, None, None, None, None),
            ]
        )
        for index, (keyname, label, actions) in enumerate(buttons):
            next_name = buttons[(index + 1) % len(buttons)][0]
            controls.append(
                (
                    name,
                    keyname,
                    'PushButton',
                    350 - (len(buttons) - index) * 77,
                    160,
                    72,
                    20,
                    3,
                    None,
                    label,
                    next_name,
                    None,
                )
            )
            for order, (event, argument) in enumerate(actions, 1):
                events.append((name, keyname, event, argument, '1', order))

    proceed = ('EndDialog', 'Return')
    cancel = ('Cancel', '&Cancel', [('EndDialog', 'Exit')])
    close = ('Close', '&Close', [proceed])
    page(
        'Welcome',
        'Install Stockfish Overlay',
        'Study recorded games and positions offline with Stockfish 19. '
        'Use engine assistance only where permitted. This installer '
        'adds a Start menu shortcut for the current user.\r\n\r\n[OverlayFolder]',
        [('Install', '&Install', [proceed]), cancel],
    )
    page(
        'Maintenance',
        'Manage Stockfish Overlay',
        'Repair the application or remove the installed files. '
        'Your separate settings and saved studies will stay on this computer.',
        [
            ('Repair', '&Repair...', [('NewDialog', 'ConfirmRepair')]),
            ('Remove', 'Re&move...', [('NewDialog', 'ConfirmRemove')]),
            cancel,
        ],
    )
    page(
        'ConfirmRepair',
        'Restore the packaged files?',
        'Close Stockfish Overlay first. Repair replaces all packaged files, '
        'including any libraries you changed. Back up replacements before continuing. '
        'Your separate settings and saved studies are kept.',
        [
            ('Back', '&Back', [('NewDialog', 'Maintenance')]),
            ('Repair', '&Repair', [('ReinstallMode', 'amus'), ('Reinstall', 'ALL'), proceed]),
            cancel,
        ],
    )
    page(
        'ConfirmRemove',
        'Remove Stockfish Overlay?',
        'Close Stockfish Overlay before continuing. This removes the program '
        'and its shortcut for this user. Your separate settings and saved studies are kept.',
        [
            ('Back', '&Back', [('NewDialog', 'Maintenance')]),
            ('Remove', '&Remove', [('Remove', 'ALL'), proceed]),
            cancel,
        ],
    )
    page(
        'Progress',
        'Updating Stockfish Overlay',
        'Please wait while Windows completes setup.',
        [('Cancel', '&Cancel', [('SpawnDialog', 'ConfirmCancel')])],
        progress=True,
        compact=True,
    )
    page(
        'ConfirmCancel',
        'Cancel setup?',
        'Continue setup or stop the current operation.',
        [
            ('Stop', '&Stop setup', [('EndDialog', 'Exit')]),
            ('Continue', '&Continue', [proceed]),
        ],
        default='Continue',
    )
    controls.extend(
        [
            ('Progress', 'Status', 'Text', 18, 85, 334, 20, 3, None, 'Preparing files...', None, None),
            ('Progress', 'Bar', 'ProgressBar', 18, 113, 334, 12, 3, None, None, None, None),
        ]
    )
    page('Success', 'Setup completed', 'Windows completed the requested operation.', [close])
    page(
        'Failure',
        'Setup failed',
        'Setup could not finish. Check that the application is closed, '
        'the package is complete and sufficient disk space is available.',
        [close],
    )
    page('Cancelled', 'Setup cancelled', 'The requested operation did not finish.', [close])
    # Native FilesInUse populates the initially empty ListBox table. Retry
    # and Exit let the user retain control of their running applications.
    page(
        'FilesInUse',
        'Some files are in use',
        'Save your work and close the listed applications before retrying. '
        'Ignoring this warning may require a restart.',
        [
            ('Retry', '&Retry', [('EndDialog', 'Retry')]),
            ('Ignore', '&Ignore', [('EndDialog', 'Ignore')]),
            ('Exit', 'E&xit setup', [('EndDialog', 'Exit')]),
        ],
        compact=True,
    )
    controls.append(
        ('FilesInUse', 'Applications', 'ListBox', 18, 83, 334, 57, 3, 'FileInUseProcess', None, None, None)
    )
    # Error dialogs receive their message, button selection and positions
    # from Windows Installer. Linking the buttons into a tab chain is invalid.
    dialogs.append(('SetupError', 50, 50, 370, 192, 0x10003, '[ProductName]', 'ErrorText', None, None))
    controls.append(('SetupError', 'ErrorText', 'Text', 18, 15, 334, 126, 3, None, None, None, None))
    for action in ('Abort', 'Cancel', 'Ignore', 'No', 'Ok', 'Retry', 'Yes'):
        button = action[0]
        label = 'OK' if action == 'Ok' else action
        controls.append(
            ('SetupError', button, 'PushButton', 149, 160, 72, 20, 3, None, '&' + label, None, None)
        )
        events.append(('SetupError', button, 'EndDialog', 'Error' + action, '1', 1))
    return {
        'Dialog': dialogs,
        'Control': controls,
        'ControlEvent': events,
        'EventMapping': [
            ('Progress', 'Bar', 'SetProgress', 'Progress'),
            ('Progress', 'Status', 'ActionText', 'Text'),
        ],
        'TextStyle': [('Normal', 'Segoe UI', 9, None, 0), ('Heading', 'Segoe UI', 14, None, 1)],
        'ActionText': [
            (action, text, None)
            for action, text in (
                ('InstallFiles', 'Installing the application'),
                ('RemoveFiles', 'Removing application files'),
                ('RemoveExistingProducts', 'Preparing to upgrade'),
                ('CreateShortcuts', 'Adding the Start menu shortcut'),
                ('RemoveShortcuts', 'Removing the Start menu shortcut'),
                ('InstallFinalize', 'Finalizing changes'),
                ('WriteRegistryValues', 'Registering installed files'),
            )
        ],
    }


def sequences():
    start = [
        ('FindRelatedProducts', 'NOT Installed', 25),
        ('AppSearch', 'NOT Installed', 50),
        ('LaunchConditions', None, 100),
        ('CostInitialize', None, 800),
        ('FileCost', None, 900),
        ('CostFinalize', None, 1000),
    ]
    finish = [
        ('Success', None, -1),
        ('Cancelled', None, -2),
        ('Failure', None, -3),
    ]
    ui = (
        start
        + [
            ('Welcome', 'NOT Installed AND NOT RESUME', 1200),
            (
                'Maintenance',
                'Installed AND NOT REMOVE AND NOT REINSTALL AND NOT RESUME AND NOT Preselected',
                1210,
            ),
            ('Progress', None, 1250),
            ('ExecuteAction', None, 1300),
        ]
        + finish
    )
    execute = start + [
        ('InstallValidate', None, 1400),
        ('InstallInitialize', None, 1500),
        ('RemoveExistingProducts', 'SFO_PREVIOUS AND NOT Installed', 1510),
        ('ProcessComponents', None, 1600),
        ('UnpublishFeatures', None, 1800),
        ('RemoveRegistryValues', None, 2600),
        ('RemoveShortcuts', None, 3200),
        ('RemoveFiles', None, 3500),
        ('RemoveFolders', None, 3600),
        ('InstallFiles', None, 4000),
        ('CreateShortcuts', None, 4500),
        ('WriteRegistryValues', None, 5000),
        ('RegisterUser', None, 6000),
        ('RegisterProduct', None, 6100),
        ('PublishFeatures', None, 6300),
        ('PublishProduct', None, 6400),
        ('InstallFinalize', None, 6600),
    ]
    # Keep the standard sequences valid for SDK validation. LaunchConditions
    # declines administrative images. The only feature disallows advertising
    # and its shortcut is non-advertised.
    admin = [
        ('LaunchConditions', None, 100),
        ('CostInitialize', None, 800),
        ('FileCost', None, 900),
        ('CostFinalize', None, 1000),
    ]
    return {
        'InstallUISequence': ui,
        'InstallExecuteSequence': execute,
        'AdminUISequence': admin + [('ExecuteAction', None, 1300)] + finish,
        'AdminExecuteSequence': admin
        + [
            ('InstallValidate', None, 1400),
            ('InstallInitialize', None, 1500),
            ('InstallAdminPackage', None, 3900),
            ('InstallFiles', None, 4000),
            ('InstallFinalize', None, 6600),
        ],
        'AdvtExecuteSequence': [
            ('CostInitialize', 'NOT ALLUSERS', 800),
            ('CostFinalize', 'NOT ALLUSERS', 1000),
            ('InstallValidate', 'NOT ALLUSERS', 1400),
            ('InstallInitialize', 'NOT ALLUSERS', 1500),
            ('PublishFeatures', 'NOT ALLUSERS', 6300),
            ('PublishProduct', 'NOT ALLUSERS', 6400),
            ('InstallFinalize', 'NOT ALLUSERS', 6600),
        ],
    }


def create_cabinet(msi, files, payload: Path):
    # The legacy FCI helper uses narrow strings and the Windows temp directory.
    # Keep filenames ASCII, even when staging beneath a Unicode profile.
    new_folder(Path.cwd() / 'data')
    stamp = time.mktime((2000, 1, 1, 12, 0, 0, 0, 0, -1))
    members = []
    for name in sorted(files):
        file_id = key('F', name)
        part = Path('data') / file_id
        with (payload / name).open('rb') as src, part.open('xb') as dst:
            shutil.copyfileobj(src, dst, 1024 * 1024)
        if digest(part) != files[name]:
            raise ValueError(f'Changed after verification: {name}')
        os.utime(part, (stamp, stamp))
        members.append((str(part), file_id))
    msi.FCICreate(CABINET, members)


def create_database(msi, schema, path: Path, tables, release, package_id):
    # Do not use msilib.init_database, which unlinks its target on entry.
    if os.path.lexists(path):
        raise FileExistsError(path)
    database = msi.OpenDatabase(path.name, msi.MSIDBOPEN_CREATE)
    try:
        for table in schema.tables:
            table.create(database)
        msi.add_data(database, '_Validation', schema._Validation_records)
        summary = database.GetSummaryInformation(16)
        for prop, value in (
            (msi.PID_TITLE, 'Installation Database'),
            (msi.PID_SUBJECT, TITLE + ' ' + release),
            (msi.PID_AUTHOR, PRODUCER),
            (msi.PID_TEMPLATE, 'x64;1033'),
            (msi.PID_REVNUMBER, package_id),
            (msi.PID_WORDCOUNT, 10),
            (msi.PID_PAGECOUNT, 500),
            (msi.PID_APPNAME, 'Stockfish Overlay packaging'),
        ):
            summary.SetProperty(prop, value)
        summary.Persist()
        del summary
        for table, rows in tables.items():
            if rows:
                msi.add_data(database, table, rows)
        launcher = str(Path('data') / key('F', EXE))
        msi.add_data(database, 'Icon', [(ICON, msi.Binary(launcher))])
        msi.add_stream(database, CABINET, CABINET)
        database.Commit()
    finally:
        database.Close()
    normalize_storage_time(path)


def build(build_dir: Path, output: Path):
    if sys.platform != 'win32' or sys.version_info[:2] != (3, 11) or struct.calcsize('P') != 8:
        raise RuntimeError('Use a Windows x64 CPython 3.11 build interpreter with msilib.')
    import msilib
    import msilib.schema

    payload, report, files = read_build(build_dir.resolve(strict=True))
    check_pair(build_dir, report, files)
    work = new_folder(output)
    release = report['diagnostic']['version']
    tables = payload_tables(payload, files, release) | sequences() | ui_tables()
    recipe = author_recipe()
    package_id = guid('package/' + files[INVENTORY] + '/' + recipe)
    filename = f'Stockfish-Overlay-{release}-windows-x64.msi'
    temporary = short_path(new_folder(work / 'temp'))
    if not str(temporary).isascii():
        raise RuntimeError('Use an ASCII build directory for the cabinet writer when 8.3 names are disabled.')
    previous = {name: os.environ.get(name) for name in ('TEMP', 'TMP')}
    original = Path.cwd()
    try:
        os.chdir(work)
        os.environ['TEMP'] = os.environ['TMP'] = str(temporary)
        create_cabinet(msilib, files, payload)
        create_database(msilib, msilib.schema, work / filename, tables, release, package_id)
    finally:
        os.chdir(original)
        for name, value in previous.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
    if verify_tree(payload) != files:
        raise ValueError('Payload changed during packaging.')
    summary = dict(
        file=filename,
        sha256=digest(work / filename),
        cabinet=digest(work / CABINET),
        inventory=files[INVENTORY],
        revision=report['revision'],
        size=(work / filename).stat().st_size,
        files=len(files),
        version=release,
        product_version=version_number(release),
        package=package_id,
        author_recipe=recipe,
    )
    with (work / 'installer.json').open('x', encoding='utf-8') as output_file:
        json.dump(summary, output_file, indent=2, sort_keys=True)
    print(json.dumps(summary, sort_keys=True))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', required=True, type=Path)
    parser.add_argument('--work', required=True, type=Path)
    args = parser.parse_args()
    build(args.bundle, args.work)
