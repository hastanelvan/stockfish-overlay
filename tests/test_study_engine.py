"""Generation, error recovery, verified startup and offscreen lifecycle checks."""

import hashlib
import os
import tempfile
import time
import unittest
from concurrent.futures import Future
from pathlib import Path
from unittest.mock import MagicMock, patch

import chess
import chess.engine
from PySide6.QtWidgets import QApplication

from analysis import Iteration, Snapshot
from engine import Analyzer, EngineBinary, EngineSession
from preferences import Options
from release_info import ENGINE_DIGEST, bundled_engine, selected_engine
from study_engine import Phase, StudyEngine, _Retire


def analysis_for(board):
    move = next(iter(board.legal_moves))
    result = Iteration(board, 1)
    result.add(dict(depth=3, pv=[move], score=chess.engine.PovScore(chess.engine.Cp(25), board.turn)))
    return result.snapshot(move, 1)


class EngineControlTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.control = StudyEngine()
        self.binary = EngineBinary(Path('engine.exe'))
        self.board = chess.Board()
        self.opt = Options(time_ms=100)

    def wait(self, condition):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            self.app.processEvents()
            if condition():
                return
            time.sleep(0.008)
        self.fail(f'{self.control.phase} {self.control.error}')

    def start_simulated(self):
        self.control.request(self.board, self.binary, self.opt)
        self.control._delay.stop()
        self.control._drive()
        return self.control.worker

    def test_bounded_executable_verification_and_no_shell(self):
        with tempfile.TemporaryDirectory() as directory:
            exe = Path(directory) / 'test & file.exe'
            exe.write_bytes(b'nonexecutable fixture')
            digest = hashlib.sha256(exe.read_bytes()).hexdigest()
            selected = EngineBinary(exe, digest)
            self.assertEqual(Path(selected.command()), exe.resolve())
            exe.write_bytes(b'changed after selection')
            with patch('chess.engine.SimpleEngine.popen') as launch:
                with self.assertRaisesRegex(ValueError, 'verification'):
                    EngineSession().get(selected)
                if os.name == 'nt':
                    for suffix in ('.cmd', '.bat', '.py', '.txt'):
                        with self.assertRaisesRegex(ValueError, 'executable'):
                            EngineSession().get(exe.with_suffix(suffix))
                launch.assert_not_called()

    def test_packaged_layout_pins_the_engine_including_manual_reselection(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder).resolve()
            with (
                patch('release_info.__file__', str(home / 'app/release_info.py')),
                patch('release_info.sys.executable', str(home / 'runtime/pythonw.exe')),
            ):
                installed = bundled_engine()
                self.assertEqual(installed.path, home / 'engine/stockfish.exe')
                self.assertEqual(installed.expected_sha256, ENGINE_DIGEST)
                self.assertEqual(selected_engine(home / 'engine/../engine/stockfish.exe'), installed)
                self.assertIsNone(selected_engine(home / 'personal.exe').expected_sha256)

    def test_bundled_identity_checked_on_launch_through_hardlink(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder).resolve()
            with (
                patch('release_info.__file__', str(home / 'app/release_info.py')),
                patch('release_info.sys.executable', str(home / 'runtime/pythonw.exe')),
                patch('chess.engine.SimpleEngine.popen') as launch,
            ):
                engine = home / 'engine/stockfish.exe'
                engine.parent.mkdir()
                engine.write_bytes(b'wrong digest, never executed')
                alias = home / 'different name.exe'
                alias.hardlink_to(engine)
                personal = home / 'personal.exe'
                personal.write_bytes(b'independently selected')
                selected = selected_engine(personal)
                self.assertEqual(Path(selected.command()), personal)
                with self.assertRaisesRegex(ValueError, 'verification'):
                    EngineSession().get(selected_engine(alias))
                # Recheck in the worker even if selection predates the alias.
                personal.unlink()
                personal.hardlink_to(engine)
                with self.assertRaisesRegex(ValueError, 'verification'):
                    EngineSession().get(selected)
                launch.assert_not_called()

    def test_an_alias_of_a_verified_engine_starts_from_its_own_directory(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder).resolve()
            data = b'verified fixture, never executed'
            with (
                patch('release_info.__file__', str(home / 'app/release_info.py')),
                patch('release_info.sys.executable', str(home / 'runtime/pythonw.exe')),
                patch('release_info.ENGINE_DIGEST', hashlib.sha256(data).hexdigest()),
            ):
                engine = bundled_engine().path
                engine.parent.mkdir()
                engine.write_bytes(data)
                alias = home / 'other.exe'
                alias.hardlink_to(engine)
                selection = selected_engine(alias)
                self.assertEqual(selection, bundled_engine())
                self.assertEqual(Path(selection.command()), engine)
                alias.unlink()
                alias.write_bytes(b'replaced after selection')
                self.assertEqual(Path(selection.command()), engine)
                engine.unlink()
                with self.assertRaises(FileNotFoundError):
                    selection.command()
                # Users can still run a separately selected trusted engine
                # when the optional packaged engine is absent.
                self.assertEqual(Path(selected_engine(alias).command()), alias)

    def test_presentation_clears_immediately_and_queued_results_are_obsolete(self):
        c = self.control
        with patch.object(Analyzer, 'start') as start:
            first = self.start_simulated()
            original = analysis_for(self.board)
            first.snapshot.emit(original)
            self.assertIs(c.snapshot, original)
            self.board.push_san('e4')
            c.request(self.board, self.binary, self.opt)
            self.assertTrue(first.cancelled.is_set())
            self.assertIsNone(c.snapshot)
            self.board.pop()
            c.request(self.board, self.binary, self.opt)
            first.snapshot.emit(original)
            first.failure.emit('stale')
            self.assertEqual(c.phase, Phase.WORKING)
            self.assertIsNone(c.snapshot)
            self.assertIsNone(c.error)
            self.assertEqual(start.call_count, 1)
            c._delay.stop()
            c._drive()
            self.assertIs(c.worker, first)
            first.finished.emit()
            self.assertEqual(start.call_count, 2)
            current = c.worker
            self.assertIsNot(current, first)
            first.snapshot.emit(original)
            self.assertIsNone(c.snapshot)
            current.snapshot.emit(original)
            self.assertIs(c.snapshot, original)
            current.finished.emit()
            c.request(None, self.binary, self.opt)
            self.assertEqual(c.phase, Phase.UNAVAILABLE)
            self.assertIsNone(c.snapshot)
            self.assertTrue(c.idle)

    def test_exit_before_result_delivery_never_publishes_ready(self):
        control = self.control
        phases = []
        control.changed.connect(lambda: phases.append(control.phase))
        with patch.object(Analyzer, 'start'):
            worker = self.start_simulated()
            control.session.engine = peer = MagicMock()
            peer.returncode = Future()
            peer.returncode.set_result(1)
            worker.snapshot.emit(analysis_for(self.board))
            worker.finished.emit()
        self.app.processEvents()
        self.assertNotIn(Phase.READY, phases)
        self.assertEqual(control.phase, Phase.ERROR)
        self.assertIsNone(control.snapshot)
        control.session.close()

    def test_one_exit_subscription_per_peer_and_late_notice_cannot_clear_replacement(self):
        control = self.control
        with patch.object(Analyzer, 'start'):
            worker = self.start_simulated()
            control.session.engine = peer = MagicMock()
            peer.returncode = Future()
            with patch.object(
                peer.returncode, 'add_done_callback', wraps=peer.returncode.add_done_callback
            ) as listen:
                worker.snapshot.emit(analysis_for(self.board))
                worker.finished.emit()
                self.board.push_san('e4')
                second = self.start_simulated()
                second.snapshot.emit(analysis_for(self.board))
                second.finished.emit()
                listen.assert_called_once()
            peer.returncode.set_result(0)
            # Queue a replacement before delivering the old peer's notice.
            control.session.close()
            third = self.start_simulated()
            control.session.engine = fresh = MagicMock()
            fresh.returncode = Future()
            snapshot = analysis_for(self.board)
            third.snapshot.emit(snapshot)
            third.finished.emit()
            self.app.processEvents()
            self.assertIs(control.snapshot, snapshot)
            self.assertEqual(control.phase, Phase.READY)
            fresh.returncode.set_result(1)
            self.app.processEvents()
            self.assertIsNone(control.snapshot)
            self.assertEqual(control.phase, Phase.ERROR)
            control.session.close()

    def test_exit_queued_while_search_finishes_preserves_forced_result(self):
        control = self.control
        with patch.object(Analyzer, 'start'), patch.object(_Retire, 'start'):
            worker = self.start_simulated()
            control.session.engine = peer = MagicMock()
            peer.returncode = Future()
            worker.snapshot.emit(analysis_for(self.board))
            self.assertEqual(control.phase, Phase.READY)
            peer.returncode.set_result(1)
            mate = chess.Board('7k/6Q1/6K1/8/8/8/8/8 b - - 0 1')
            control.request(mate, self.binary, self.opt)
            self.app.processEvents()
            self.assertEqual(control.phase, Phase.TERMINAL)
            self.assertIsNone(control.error)
            self.assertEqual(control.snapshot.evaluation.text, '1-0')
            worker.finished.emit()
            control.closer.run()
            control.closer.finished.emit()
            self.assertTrue(control.idle)
            self.assertEqual(control.phase, Phase.TERMINAL)

    def test_missing_engine_forced_position_pause_and_error_recovery(self):
        c = self.control
        with patch.object(Analyzer, 'start') as start:
            c.request(self.board, None, self.opt)
            self.assertEqual(c.phase, Phase.MISSING)
            c.request(self.board, self.binary, self.opt, paused=True)
            self.assertEqual(c.phase, Phase.PAUSED)
            c.request(chess.Board('7k/6Q1/6K1/8/8/8/8/8 b - - 0 1'), None, self.opt)
            self.assertEqual(c.phase, Phase.TERMINAL)
            self.assertEqual(c.snapshot.evaluation.text, '1-0')
            start.assert_not_called()
            worker = self.start_simulated()
            worker.failure.emit('disconnected')
            worker.finished.emit()
            self.assertEqual(c.phase, Phase.ERROR)
            self.assertEqual(c.error, 'disconnected')
            retry = self.start_simulated()
            retry.finished.emit()
            self.assertEqual(c.phase, Phase.ERROR)
            self.assertIn('No analysis', c.error)
            self.assertIsNone(c.snapshot)

    def test_precancel_timer_and_delayed_engine_exit(self):
        c = self.control
        c.request(self.board, self.binary, self.opt)
        self.assertTrue(c.shutdown())
        self.assertFalse(c._delay.isActive())
        other = StudyEngine()
        other.session.engine = engine = MagicMock()
        engine.returncode.result.side_effect = [TimeoutError('still closing'), 0]
        self.assertFalse(other.shutdown())
        self.wait(lambda: other.phase == Phase.ERROR)
        self.assertIs(other.session.engine, engine)
        self.assertFalse(other.shutdown())
        self.wait(lambda: other.idle)
        self.assertIsNone(other.session.engine)
        self.assertTrue(other.shutdown())

    def test_forced_results_require_valid_material_last_move_and_history(self):
        controller = self.control
        nulls = chess.Board()
        for _ in range(16):
            nulls.push(chess.Move.null())
        illegal = (
            chess.Board('rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/QNBQKBNR w Kkq - 150 76'),
            chess.Board('8/8/8/8/4P3/8/8/K5k1 b - e3 150 76'),
            nulls,
        )
        with patch.object(Analyzer, 'start') as start:
            for position in illegal:
                with self.subTest(fen=position.fen(en_passant='fen')):
                    self.assertTrue(position.is_valid())
                    self.assertIsNotNone(position.outcome())
                    controller.request(chess.Board('7k/6Q1/6K1/8/8/8/8/8 b - - 0 1'), None, self.opt)
                    self.assertIsNotNone(controller.snapshot)
                    controller.request(position, self.binary, self.opt)
                    self.assertEqual(controller.phase, Phase.UNAVAILABLE)
                    self.assertIsNone(controller.snapshot)
                    self.assertIsNone(controller.board)
                    self.assertTrue(controller.idle)
                    with self.assertRaises(ValueError):
                        Snapshot.terminal(position)
            start.assert_not_called()
        position = chess.Board()
        for san in ('Nf3', 'Nf6', 'Ng1', 'Ng8') * 4:
            position.push_san(san)
        controller.request(position, None, self.opt)
        self.assertEqual(controller.phase, Phase.TERMINAL)
        self.assertEqual(controller.snapshot.outcome.termination, chess.Termination.FIVEFOLD_REPETITION)

    def test_diagram_classification_and_study_history_have_distinct_requirements(self):
        board = chess.Board('7k/8/8/p1p1p1p1/P1P1P1P1/8/8/K7 w - - 0 50')
        board.push_san('Kb1')
        self.assertEqual(Snapshot.terminal(board).outcome.result(), '1/2-1/2')
        with self.assertRaises(ValueError):
            Snapshot.terminal(board, verify_history=True)
        self.control.request(board, None, self.opt)
        self.assertEqual(self.control.phase, Phase.UNAVAILABLE)
        self.assertIsNone(self.control.snapshot)

    def test_nonterminal_tail_does_not_hide_prior_automatic_draw(self):
        board = chess.Board()
        for san in ('Nf3', 'Nf6', 'Ng1', 'Ng8') * 4:
            board.push_san(san)
        board.push_san('e4')
        self.assertIsNone(board.outcome())
        with self.assertRaises(ValueError):
            Snapshot.terminal(board, verify_history=True)
        for binary, paused in ((None, False), (self.binary, True), (self.binary, False)):
            with self.subTest(binary=binary, paused=paused):
                self.control.request(board, binary, self.opt, paused=paused)
                self.assertEqual(self.control.phase, Phase.UNAVAILABLE)
                self.assertIsNone(self.control.board)
                self.assertTrue(self.control.idle)

    def test_cancellation_during_validation_prevents_start(self):
        session = MagicMock()
        worker = Analyzer(self.board, self.binary, 0.1, session)

        def cancel(board):
            worker.requestInterruption()
            return board

        with patch('engine.validate_position', side_effect=cancel):
            worker._analyse(session)
        session.get.assert_not_called()

    def test_pause_during_binary_verification_does_not_spawn(self):
        control = self.control
        with patch.object(Analyzer, 'start'):
            control.request(self.board, self.binary, self.opt)
            control._delay.stop()
            control._drive()
        worker = control.worker

        def verify():
            control.request(self.board, self.binary, self.opt, paused=True)
            return 'verified.exe'

        with (
            patch.object(EngineBinary, 'command', side_effect=verify) as check,
            patch.object(chess.engine.SimpleEngine, 'popen') as spawn,
        ):
            worker.run()
            check.assert_called_once()
            spawn.assert_not_called()
        worker.finished.emit()
        self.assertTrue(worker.cancelled.is_set())
        self.assertIsNone(control.session.engine)
        self.assertEqual(control.phase, Phase.PAUSED)
        self.assertTrue(control.idle)

    def test_cancellation_during_options_does_not_start_a_search(self):
        for setting in ('strength', 'resource'):
            with self.subTest(setting=setting):
                session = EngineSession()
                session.engine = peer = MagicMock()
                session.path = self.binary
                peer.returncode.done.return_value = False
                peer.options = {
                    key: chess.engine.Option(key, 'spin', 1, 1, maximum, None)
                    for key, maximum in (('Threads', 16), ('Hash', 512))
                }
                worker = Analyzer(self.board, self.binary, 0.1, session, threads=1, hash_mb=32)
                signals = []
                worker.snapshot.connect(signals.append)
                worker.failure.connect(signals.append)

                def options(*args, worker=worker, setting=setting):
                    worker.requestInterruption()
                    return ({}, 'Full strength') if setting == 'strength' else {}

                with patch(f'engine.{setting}_options', side_effect=options) as read:
                    worker.run()
                    read.assert_called_once()
                peer.analysis.assert_not_called()
                self.assertTrue(worker.cancelled.is_set())
                self.assertEqual(signals, [])
                self.assertIs(session.engine, peer)
                session.close()
                peer.quit.assert_called_once()

    def test_unavailable_retires_engine_and_late_error_preserves_mate(self):
        control = self.control
        control.binary = self.binary
        control.session.engine = child = MagicMock()
        with patch.object(_Retire, 'start'):
            control.request(None, self.binary, self.opt)
            self.assertIsNotNone(control.closer)
            closer = control.closer
            board = chess.Board('7k/6Q1/6K1/8/8/8/8/8 b - - 0 1')
            control.request(board, self.binary, self.opt)
            closer.error = 'cleanup failed'
            closer.finished.emit()
            self.assertEqual(control.phase, Phase.TERMINAL)
            self.assertEqual(control.snapshot.evaluation.text, '1-0')
            self.assertEqual(control.error, 'cleanup failed')
            self.assertIs(control.session.engine, child)
        control.request(chess.Board(None), self.binary, self.opt)
        self.assertIsNone(control.snapshot)
        self.assertEqual(control.phase, Phase.UNAVAILABLE)
        self.wait(lambda: control.idle)
        self.assertIsNone(control.session.engine)

    @unittest.skipUnless(os.environ.get('STOCKFISH_TEST_ENGINE'), 'STOCKFISH_TEST_ENGINE not set')
    def test_real_engine_reuse_flip_equivalent_fen_and_shutdown(self):
        c = self.control
        program = EngineBinary(Path(os.environ['STOCKFISH_TEST_ENGINE']))
        real = chess.engine.SimpleEngine.popen
        procs = []

        def spawn(*args, **kwargs):
            engine = real(*args, **kwargs)
            procs.append(engine)
            return engine

        try:
            with patch('chess.engine.SimpleEngine.popen', side_effect=spawn):
                for token in (None, 'e4', 'c5'):
                    if token:
                        self.board.push_san(token)
                    c.request(self.board, program, self.opt)
                    self.assertIsNone(c.snapshot)
                    self.wait(lambda: c.phase == Phase.READY and c.worker is None)
                    self.assertEqual(c.snapshot.fen, self.board.fen())
                    self.assertIsNotNone(c.snapshot.evaluation)
                    self.assertIs(c.snapshot.evaluation, c.snapshot.lines[0].evaluation)
                    self.assertEqual(len(c.snapshot.lines), 3)
                self.assertEqual(len(procs), 1)
                c.request(self.board, program, self.opt, paused=True)
                self.assertIsNone(c.snapshot)
                self.wait(lambda: c.idle)
                self.assertEqual(procs[0].returncode.result(timeout=2), 0)
                c.request(self.board, program, Options(time_ms=5000, depth=30, candidate_count=2))
                self.wait(lambda: len(procs) == 2 and c.worker is not None)
                self.assertFalse(c.shutdown())
                self.wait(lambda: c.idle)
                self.assertEqual(procs[1].returncode.result(timeout=2), 0)
                self.assertIsNone(c.snapshot)
        finally:
            c.shutdown()
            self.wait(lambda: c.idle)
