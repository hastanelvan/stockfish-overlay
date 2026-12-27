"""Language changes must only repaint UI text, including pending engine output."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import chess
from PySide6.QtCore import QRect, QSettings
from PySide6.QtWidgets import QApplication

from app import Analyzer, MainWindow
from auto_app import AutoWindow
from i18n import Message
from tracker import CalibrationError


class LanguageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        settings = QSettings(str(Path(directory.name) / 'settings.ini'), QSettings.Format.IniFormat)
        for module in ('app', 'auto_app'):
            mock = patch(f'{module}.QSettings', return_value=settings)
            mock.start()
            self.addCleanup(mock.stop)

    def test_first_launch_and_preference_shared_across_modes(self):
        auto = AutoWindow()
        self.addCleanup(auto.close)
        self.assertEqual(auto.start_button.text(), 'Start automatic tracking')
        self.assertEqual(auto.language.toggle_button.text(), 'TR')
        auto.resync_turn.setCurrentIndex(2)
        auto.castling.setText('Kq')
        auto.en_passant.setText('e3')
        self.assertEqual(auto.en_passant.accessibleName(), 'En passant target')
        auto.language.toggle_button.click()
        self.assertEqual(auto.start_button.text(), 'Otomatik takibi başlat')
        self.assertEqual(auto.language.toggle_button.text(), 'EN')
        self.assertIs(auto.resync_turn.currentData(), False)
        self.assertEqual(auto.resync_turn.currentText(), 'Siyah oynayacak')
        self.assertEqual(auto.castling.text(), 'Kq')
        self.assertEqual(auto.en_passant.text(), 'e3')
        self.assertEqual(auto.en_passant.accessibleName(), 'Geçerken alma karesi')
        self.assertEqual(auto.en_passant.placeholderText(), 'Otomatik / d6 / -')
        manual = MainWindow()
        self.addCleanup(manual.close)
        self.assertEqual(manual.strength.currentText(), 'Tam güç')
        manual.language.toggle_button.click()
        self.assertEqual(manual.strength.currentText(), 'Full strength')
        reopened = AutoWindow()
        self.addCleanup(reopened.close)
        self.assertEqual(reopened.start_button.text(), 'Start automatic tracking')

    def test_manual_switch_during_analysis_keeps_history_and_result(self):
        window = MainWindow()
        self.addCleanup(window.close)
        window.engine_path.setText(__file__)
        window.overlay.set_board(QRect(0, 0, 400, 400))
        window.uci_entry.setText('e2e4')
        window.apply_uci()
        with patch.object(Analyzer, 'start') as start:
            window.analyze()
            worker = window.worker
            window.language.toggle_button.click()
            self.assertEqual(window.status_label.text(), 'Stockfish analiz ediyor...')
            worker.effective_strength_text = Message('Full strength (engine Elo limit {})', 3190)
            worker.success.emit('e7e5', 'e5', Message('Mate {}', '+3'))
            self.assertEqual(window.status_label.text(), 'Tam güç (motorun Elo üst sınırı 3190) | Önerilen hamle: e5 (e7e5) | Mat +3')
            window.language.toggle_button.click()
            self.assertEqual(window.status_label.text(), 'Full strength (engine Elo limit 3190) | Suggested move: e5 (e7e5) | Mate +3')
            self.assertEqual(window.overlay.uci, 'e7e5')
            self.assertEqual(window._input_board().move_stack, [chess.Move.from_uci('e2e4')])
            self.assertIs(window.worker, worker)
            start.assert_called_once()

    def test_recognition_error_rerenders_without_capturing_again(self):
        window = AutoWindow()
        self.addCleanup(window.close)
        window.running = window.board_visible = True
        failure = CalibrationError(Message('{}: unclear piece or marker.', 'e4'))
        with patch.object(window, '_screenshot', side_effect=failure) as capture:
            window.resync_position()
            self.assertIn('e4: unclear piece or marker.', window.status.text())
            window.language.toggle_button.click()
            self.assertEqual(window.status.text(), 'Yeniden okuma bekleniyor: e4: taş veya işaret net okunamadı.')
            capture.assert_called_once()
