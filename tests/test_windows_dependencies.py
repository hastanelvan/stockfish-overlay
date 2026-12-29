"""An already-installed host redistributable cannot mask a missing packaged file."""

import unittest

from tools.msvc import REDIST
from tools.windows_dependencies import imports, validate

CV = 'runtime/Lib/site-packages/cv2.pyd'


class DependencyTests(unittest.TestCase):
    def test_private_runtime_cannot_be_resolved_by_the_host(self):
        dependencies = [
            'python315.dll',
            'KERNEL32.dll',
            'MSVCP140.dll',
            'CONCRT140.dll',
            'vcruntime140_1.dll',
            'api-ms-win-crt-time-l1-1-0.dll',
        ]
        files = {CV: dependencies, 'runtime/python315.dll': []}
        files.update({'runtime/' + name: [] for name in REDIST})
        validate(files)
        del files['runtime/concrt140.dll']
        with self.assertRaisesRegex(ValueError, 'concrt140'):
            validate(files)
        files['other/concrt140.dll'] = []
        with self.assertRaisesRegex(ValueError, 'concrt140'):
            validate(files)

    def test_only_qt_uses_the_binding_private_search_path(self):
        extension = 'runtime/Lib/site-packages/numpy/_core/test.pyd'
        files = {
            'runtime/Lib/site-packages/PySide6/plugins/platforms/qwindows.dll': ['qt6Gui.dll'],
            'runtime/Lib/site-packages/pyside6/Qt6Gui.dll': ['icuuc.dll'],
            extension: ['vcruntime140.dll'],
            'runtime/Lib/site-packages/numpy.libs/scipy.dll': ['vcruntime140.dll'],
            'runtime/vcruntime140.dll': [],
        }
        validate(files)
        for target in (extension, CV):
            for dependency in ('scipy.dll', 'qt6Gui.dll'):
                with (
                    self.subTest(target=target, dependency=dependency),
                    self.assertRaisesRegex(ValueError, dependency.casefold()),
                ):
                    validate(files | {target: [dependency]})

    def test_static_and_delay_dependencies_and_rejected_output(self):
        report = 'Dump of file C:\\dir\\runtime\\Lib\\site-packages\\cv2.pyd\n'
        report += '    Kernel32.dll\n    PYTHON315.dll\nDelay load\n    Missing.DLL\n'
        self.assertEqual(imports(report, CV), ['kernel32.dll', 'missing.dll', 'python315.dll'])
        with self.assertRaisesRegex(ValueError, 'No import'):
            imports('unsupported tool output', CV)
        with self.assertRaisesRegex(ValueError, 'Unrecognized'):
            imports(r'    somewhere\unexpected.dll', CV)
        self.assertEqual(imports('File Type: DLL', 'runtime/python3.dll'), [])
