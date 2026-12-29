"""File-only setup checks. Never register or run an MSI in the unit suite."""

import copy
import hashlib
import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from tools import windows_msi as setup
from tools import windows_msi_audit as audit
from tools import windows_runtime as runtime
from tools import windows_sources as sources
from tools.package_inputs import ROOT, digest
from tools.windows_integrity import INVENTORY, archive, inventory, seal, verify_tree

RELEASE = '1.0.0-rc.1'
SUMMARY = {7: b'x64;1033', 14: 500, 15: 10}


def details(path):
    if path.suffix == '.exe':
        return '1.0.0.1', '1033', None
    return None, None, (0, -2, 5, -4)


def stored(table):
    return [tuple('' if v is None else str(v) for v in row) for row in table]


def change(rows, match, column, value):
    index = next(i for i, row in enumerate(rows) if row[: len(match)] == match)
    values = list(rows[index])
    values[column] = value
    rows[index] = tuple(values)


class SetupDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.build = Path(self.enterContext(tempfile.TemporaryDirectory(prefix='çalışma (1) ')))
        self.payload = self.build / 'portable'
        for name in sorted(setup.REQUIRED - {INVENTORY}):
            file = self.payload / name
            file.parent.mkdir(exist_ok=True, parents=True)
            file.write_bytes(b'1' * 40 if name == 'REVISION' else name.encode('ascii'))
        seal(self.payload)
        self.files = verify_tree(self.payload)
        self.seal = self.files[INVENTORY]
        self.enterContext(patch.object(setup, 'file_details', details))
        data = setup.payload_tables(self.payload, self.files, RELEASE) | setup.sequences() | setup.ui_tables()
        self.tables = {name: stored(rows) for name, rows in data.items()}
        self.tables['Icon'] = [('Overlay.exe',)]

    def check(self, tables):
        audit.check_policy(tables, SUMMARY, RELEASE, self.seal)
        return audit.map_files(tables, self.payload, self.files)

    def test_round_trip_verifies_sequence_and_all_files(self):
        resolved = self.check(self.tables)
        self.assertEqual(list(resolved), [setup.key('F', name) for name in sorted(self.files)])
        self.assertEqual(
            [item[1] for item in resolved.values()], [self.files[name] for name in sorted(self.files)]
        )
        self.assertEqual(len(self.tables['Registry']), len(resolved))
        self.assertEqual(dict(self.tables['Property'])['MSIRESTARTMANAGERCONTROL'], 'DisableShutdown')

    def test_build_receipt_binds_source_and_runtime(self):
        review = dict(
            inventory=self.seal,
            payload_files=len(self.files),
            revision='1' * 40,
            launcher=self.files[setup.EXE],
            engine=self.files['engine/stockfish.exe'],
            diagnostic=dict(child_exit=0, app_local_crt=6, sha256_provider='Windows CNG', profile='round-trip'),
        )
        path = self.build / 'review.json'
        path.write_text(json.dumps(review))
        self.assertEqual(setup.read_build(self.build), (self.payload, review, self.files))
        for key in review:
            with self.subTest(key=key), self.assertRaises(ValueError):
                altered = (
                    review['diagnostic'] | dict(child_exit=1, app_local_crt=5)
                    if key == 'diagnostic'
                    else 'wrong'
                )
                path.write_text(json.dumps(review | {key: altered}))
                setup.read_build(self.build)
        for key in review['diagnostic']:
            with self.subTest(field=key), self.assertRaises(ValueError):
                altered = review['diagnostic'] | {key: 'wrong'}
                path.write_text(json.dumps(review | {'diagnostic': altered}))
                setup.read_build(self.build)
            with self.subTest(missing=key), self.assertRaises(ValueError):
                incomplete = review['diagnostic'].copy()
                del incomplete[key]
                path.write_text(json.dumps(review | {'diagnostic': incomplete}))
                setup.read_build(self.build)
        with self.assertRaises(ValueError):
            path.write_text(json.dumps(review | {'diagnostic': dict(child_exit=0, app_local_crt=6)}))
            setup.read_build(self.build)

    def test_version_range_and_component_identity(self):
        self.assertEqual(setup.version_number(RELEASE), '0.99.1')
        self.assertEqual(setup.version_number('1.0.0-rc.65535'), '0.99.65535')
        self.assertEqual(setup.version_number('1.0.0'), '1.0.0')
        for bad in ('1.0', '1.0.1', '1.0.0-rc.0', '1.0.0-rc.01', '1.0.0-rc.65536', '../rc.1'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                setup.version_number(bad)
        future = setup.payload_tables(self.payload, self.files, '1.0.0-rc.2')
        self.assertEqual(stored(future['Component']), self.tables['Component'])
        before = dict(self.tables['Property'])
        after = dict(future['Property'])
        self.assertEqual(before['UpgradeCode'], after['UpgradeCode'])
        self.assertNotEqual(before['ProductCode'], after['ProductCode'])
        self.assertNotEqual(
            before['ProductCode'], dict(setup.properties(RELEASE, '2' * 64)['Property'])['ProductCode']
        )
        self.assertEqual(
            {r[4:] for r in self.tables['Upgrade']}, {('0', '', 'SFO_PREVIOUS'), ('258', '', 'SFO_CURRENT')}
        )

    def test_missing_recovery_and_execution_rows_fail(self):
        for table, prefix in (
            ('InstallUISequence', ('ExecuteAction',)),
            ('AdminUISequence', ('Failure',)),
            ('ControlEvent', ('ConfirmRepair', 'Repair', 'Reinstall')),
            ('ControlEvent', ('FilesInUse', 'Retry')),
            ('ControlEvent', ('SetupError', 'A')),
            ('Dialog', ('FilesInUse',)),
            ('Property', ('ErrorDialog',)),
            ('Property', ('PROMPTROLLBACKCOST',)),
            ('RemoveFile', ('EmptyOverlayFolder',)),
            ('LaunchCondition', ('Installed OR NOT SFO_CURRENT',)),
        ):
            with self.subTest(table=table, prefix=prefix), self.assertRaises(ValueError):
                changed = copy.deepcopy(self.tables)
                changed[table] = [row for row in changed[table] if row[: len(prefix)] != prefix]
                self.check(changed)

    def test_unsafe_actions_and_policy_fail(self):
        for table, match, column, value in (
            ('InstallExecuteSequence', ('RemoveFiles',), 1, '0'),
            ('InstallExecuteSequence', ('InstallFiles',), 1, '0'),
            ('InstallExecuteSequence', ('RemoveExistingProducts',), 2, '1300'),
            ('AdvtExecuteSequence', ('PublishProduct',), 1, ''),
            ('Property', ('ProductCode',), 1, setup.guid('other')),
            ('Property', ('ProductVersion',), 1, '1.0.0'),
            ('Property', ('MSIRESTARTMANAGERCONTROL',), 1, '0'),
            ('ControlEvent', ('ConfirmRepair', 'Repair', 'ReinstallMode'), 3, 'omus'),
            ('ControlEvent', ('ConfirmCancel', 'Continue'), 3, 'Exit'),
            ('Feature', (), 5, '2'),
            ('Upgrade', (), 4, '512'),
            ('Directory', ('OverlayFolder',), 1, 'TARGETDIR'),
            ('Directory', ('OverlayFolder',), 2, '..|Stockfish Overlay'),
            ('Directory', ('LocalAppDataFolder',), 2, 'OTHER|.'),
            ('Directory', ('ProgramMenuFolder',), 2, 'OTHER|.'),
            ('Directory', ('TARGETDIR',), 2, 'OTHER|SourceDir'),
            ('Component', (), 1, self.tables['Component'][1][1]),
            ('Registry', (), 1, '2'),
            ('Registry', (), 2, 'Software\\Other'),
            ('RemoveFile', (), 2, '*'),
            ('RemoveFile', (), 3, 'LocalAppDataFolder'),
            ('Shortcut', (), 4, 'another.exe'),
            ('Shortcut', (), 5, '--tracking'),
            ('Media', (), 3, 'remote.cab'),
            ('File', (), 7, '2'),
            ('File', (setup.key('F', setup.EXE),), 4, '99.0.0.1'),
            ('MsiFileHash', (), 2, '1'),
        ):
            with self.subTest(name=table, match=match, column=column), self.assertRaises(ValueError):
                changed = copy.deepcopy(self.tables)
                change(changed[table], match, column, value)
                self.check(changed)

    def test_disallowed_properties_and_extra_actions(self):
        for props in (('ARPNOREMOVE', '1'), ('ALLUSERS', '2'), ('MSIINSTALLPERUSER', '1')):
            with self.subTest(property=props[0]), self.assertRaises(ValueError):
                self.check(self.tables | {'Property': self.tables['Property'] + [props]})
        with self.assertRaises(ValueError):
            self.check(self.tables | {'CustomAction': [('Launch',)]})
        for index, value in ((7, b'Intel;1033'), (14, 200), (15, 2)):
            with self.subTest(index=index), self.assertRaises(ValueError):
                audit.check_policy(self.tables, SUMMARY | {index: value}, RELEASE, self.seal)

    def test_only_safe_paths_and_unique_aliases(self):
        for name in (
            '../outside',
            'NUL.bin',
            'runtime/[x].py',
            'runtime/a;1.py',
            'app\\file',
            '/etc',
            'a' * 151,
        ):
            with self.subTest(name=name), self.assertRaises(ValueError):
                setup.payload_tables(self.payload, self.files | {name: '1' * 64}, RELEASE)
        changed = copy.deepcopy(self.tables)
        first, second = changed['File'][:2]
        alias = second[2].split('|')[0] + '|' + first[2].split('|')[1]
        change(changed['File'], (first[0],), 2, alias)
        with self.assertRaises(ValueError):
            self.check(changed)
        with patch.object(setup, 'short_name', side_effect=lambda _, path: 'DUPL|' + Path(path).name):
            with self.assertRaises(ValueError):
                setup.payload_tables(self.payload, self.files, RELEASE)

    def test_repair_and_removal_require_explicit_confirmation(self):
        events = self.tables['ControlEvent']
        self.assertIn(('Maintenance', 'Repair', 'NewDialog', 'ConfirmRepair', '1', '1'), events)
        self.assertIn(('ConfirmRepair', 'Repair', 'ReinstallMode', 'amus', '1', '1'), events)
        self.assertIn(('ConfirmRepair', 'Repair', 'Reinstall', 'ALL', '1', '2'), events)
        self.assertIn(('ConfirmRemove', 'Remove', 'Remove', 'ALL', '1', '1'), events)
        self.assertEqual({r[0] for r in events if r[2] == 'Remove'}, {'ConfirmRemove'})
        error_buttons = {r[3] for r in events if r[0] == 'SetupError'}
        self.assertEqual(
            error_buttons,
            {'ErrorAbort', 'ErrorCancel', 'ErrorIgnore', 'ErrorNo', 'ErrorOk', 'ErrorRetry', 'ErrorYes'},
        )
        self.assertEqual({r[3] for r in events if r[0] == 'FilesInUse'}, {'Retry', 'Ignore', 'Exit'})
        self.assertTrue(
            any(row[2] == 'ListBox' and row[8] == 'FileInUseProcess' for row in self.tables['Control'])
        )


class CorrespondingSourcesTests(unittest.TestCase):
    def test_check_pair_rereads_archives_and_rejects_changes(self):
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        output = work / 'artifacts'
        output.mkdir()
        archives = {}
        for variant in ('windows-x64-portable', 'sources'):
            folder = work / variant
            folder.mkdir()
            (folder / 'REVISION').write_bytes(b'1' * 40)
            seal(folder)
            target = output / f'Stockfish-Overlay-{sources.VERSION}-{variant}.zip'
            archive(folder, target)
            archives[target.name] = digest(target)
        report = dict(diagnostic=dict(version=sources.VERSION), files=archives)
        listing = output / INVENTORY
        listing.write_bytes(inventory(archives))
        files = verify_tree(work / 'windows-x64-portable')
        with patch.object(sources, 'check_sources') as compare_sources:
            sources.check_pair(work, report, files)
            compare_sources.assert_called_once_with(verify_tree(work / 'sources'), files)
        with self.assertRaisesRegex(ValueError, 'release'):
            sources.check_pair(work, report | {'diagnostic': {'version': '1.0.0-rc.614'}}, files)
        with self.assertRaisesRegex(ValueError, 'staging'):
            sources.check_pair(work, report, files | {'new': '0' * 64})
        with target.open('ab') as changed:
            changed.write(b'changed')
        with self.assertRaisesRegex(ValueError, 'digest'):
            sources.check_pair(work, report, files)
        listing.write_bytes(b'')
        with self.assertRaisesRegex(ValueError, 'checksums'):
            sources.check_pair(work, report, files)

    def test_required_code_notices_and_weights_match(self):
        expected = sorted(sources.REQUIRED | {'README.md'})
        self.enterContext(patch.object(sources, 'snapshot', return_value=('1' * 40, expected)))
        project = {
            'project/' + name: hashlib.sha256(sources.source_bytes(ROOT / name)).hexdigest()
            for name in expected
        }
        src = {
            'REVISION': hashlib.sha256(b'1' * 40 + b'\n').hexdigest(),
            'README.txt': hashlib.sha256(sources.COMPANION_INFO.encode()).hexdigest(),
            'stockfish/src/' + sources.NET: sources.NET_SHA256,
            **project,
            **{'upstream/' + item.filename: item.sha256 for item in sources.source_inputs()},
        }
        files = {
            'REVISION': src['REVISION'],
            'LICENSE': src['project/LICENSE'],
            'THIRD_PARTY_NOTICES.md': src['project/THIRD_PARTY_NOTICES.md'],
            'README.txt': src['project/windows/README.txt'],
            'licenses/input-lock.json': src['project/windows/inputs.json'],
            'app/desktop_start.py': src['project/windows/desktop_start.py'],
            'engine/stockfish.exe': sources.stockfish_archive.ENGINE_SHA256,
            'runtime/python315.dll': '2' * 64,
            'runtime/qt.conf': '3' * 64,
            'licenses/native/qt.json': '4' * 64,
            'licenses/native/numpy.json': '5' * 64,
            'licenses/qt/GPL-3.0-only.txt': '6' * 64,
            'Stockfish Overlay.exe': '7' * 64,
            **{
                'app/' + name: src['project/' + name]
                for name in [*(m + '.py' for m in sources.MODULES), *sources.RESOURCES]
            },
        }
        # Synthetic files make no claims about actual release hashes.
        stockfish = inventory({'stockfish/src/' + sources.NET: sources.NET_SHA256})
        self.enterContext(patch.object(sources, 'STOCKFISH_SOURCES', hashlib.sha256(stockfish).hexdigest()))
        self.enterContext(patch.dict(runtime.NATIVE, qt='4' * 64, numpy='5' * 64))
        self.enterContext(patch.object(runtime, 'RUNTIME_SHA256', runtime.runtime_fingerprint(files)))
        sources.check_sources(src, files)
        replaced = {'REVISION': hashlib.sha256(b'2' * 40 + b'\n').hexdigest()}
        with self.assertRaisesRegex(ValueError, 'revision'):
            sources.check_sources(src | replaced, files | replaced)
        self.assertEqual(src['project/tools/windows_msi.py'], setup.author_recipe())
        for key in (
            'project/README.md',
            'project/tools/windows_msi.py',
            'project/tools/windows_msi_audit.py',
            'project/docs/windows.md',
            'stockfish/src/' + sources.NET,
            'README.txt',
            'REVISION',
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                sources.check_sources({k: v for k, v in src.items() if k != key}, files)
        with self.assertRaisesRegex(ValueError, 'checkout'):
            sources.check_sources(src | {'project/tools/windows_msi.py': '0' * 64}, files)
        for file in (
            'engine/stockfish.exe',
            'app/study.py',
            'LICENSE',
            'README.txt',
            'runtime/python315.dll',
            'runtime/qt.conf',
            'runtime/unreviewed.dll',
            'Stockfish Overlay.exe',
            'licenses/native/qt.json',
            'licenses/qt/GPL-3.0-only.txt',
            'app/extra.py',
            'another.dll',
        ):
            with self.subTest(file=file), self.assertRaises(ValueError):
                sources.check_sources(src, files | {file: '0' * 64})
        for file in (
            'stockfish/Copying.txt',
            'upstream/unexpected.zip',
            'README.txt',
            'other.bin',
            'project/AGENTS.md',
        ):
            with self.subTest(file=file), self.assertRaises(ValueError):
                sources.check_sources(src | {file: '0' * 64}, files)
        for file in ('app/study.py', 'runtime/qt.conf', 'licenses/native/numpy.json'):
            with self.subTest(removed=file), self.assertRaises(ValueError):
                sources.check_sources(src, {k: v for k, v in files.items() if k != file})
        with patch.dict(runtime.NATIVE, qt='0' * 64), self.assertRaisesRegex(ValueError, 'receipt'):
            sources.check_sources(src, files)

    def test_msi_tools_import_without_third_party_packages(self):
        for tool in ('windows_msi', 'windows_msi_audit'):
            result = subprocess.run(
                [
                    sys.executable,
                    '-I',
                    '-S',
                    '-B',
                    '-X',
                    'utf8',
                    str(ROOT / 'tools' / (tool + '.py')),
                    '--help',
                ],
                capture_output=True,
                timeout=15,
                check=False,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(b'--bundle', result.stdout)


class CompoundStorageTests(unittest.TestCase):
    def sample(self):
        data = bytearray(1024)
        data[:8] = bytes.fromhex('d0cf11e0a1b11ae1')
        struct.pack_into('<H', data, 30, 9)
        data[512:534] = 'Root Entry\0'.encode('utf-16le')
        data[512 + 66] = 5
        data[512 + 80 : 512 + 96] = uuid.UUID('000c1084-0000-0000-c000-000000000046').bytes_le
        data[620:628] = b'12345678'
        return data

    def test_normalization_writes_only_timestamp_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / 'sample.msi'
            data = self.sample()
            path.write_bytes(data)
            setup.normalize_storage_time(path)
            setup.normalize_storage_time(path)
            self.assertEqual(path.read_bytes(), data[:620] + bytes(8) + data[628:])

    def test_malformed_root_is_left_intact(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / 'sample.msi'
            for offset in (0, 30, 48, 512, 578, 592):
                data = self.sample()
                data[offset] ^= 1
                path.write_bytes(data)
                with self.subTest(offset=offset), self.assertRaises(ValueError):
                    setup.normalize_storage_time(path)
                self.assertEqual(path.read_bytes(), data)

    @unittest.skipUnless(os.name == 'nt', 'Windows Installer metadata API required')
    def test_native_empty_file_has_zero_hash_parts(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / '__init__.py'
            path.touch()
            self.assertEqual(setup.file_details(path), (None, None, (0, 0, 0, 0)))
