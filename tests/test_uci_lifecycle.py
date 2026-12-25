"""Exercise actual child pipes and cleanup, without a desktop or external engine."""
import gc
import sys
import tempfile
import time
import unittest
import warnings
from pathlib import Path

import chess
from PySide6.QtWidgets import QApplication

from app import Analyzer, EngineSession


class UciLifecycleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def launch(self, mode, **options):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        signal_path = Path(folder.name) / 'ready'
        command = [sys.executable, '-I', '-B', str(Path(__file__).with_name('uci_fixture.py')),
                   mode, str(signal_path)]
        session = EngineSession()
        self.addCleanup(session.close)
        worker = Analyzer(chess.Board(), command, 0.1, session, multipv=3, **options)
        results, errors = [], []
        worker.variations.connect(results.append)
        worker.failure.connect(errors.append)
        return session, worker, results, errors, signal_path

    def test_scores_belong_to_the_same_record_as_the_pv(self):
        for mode, score in (('partial', 'No evaluation'), ('bound', '+0.10')):
            with self.subTest(mode=mode):
                session, worker, results, errors, _ = self.launch(mode)
                worker.run()
                self.assertFalse(errors)
                self.assertEqual(results[0][0]['uci'], 'd2d4')
                self.assertEqual(results[0][0]['score'], score)
                child = session.engine
                session.close()
                self.assertEqual(child.returncode.result(timeout=3), 0)

    def test_mixed_depth_never_combines_two_iterations(self):
        _, worker, results, errors, _ = self.launch('mixed')
        worker.run()
        self.assertFalse(errors)
        self.assertEqual(results[0][0]['uci'], 'g1f3')
        self.assertTrue(all(r['score'] not in ('+0.60', '+0.40') for r in results[0]))

    def test_study_uses_complete_ranks_when_practice_bestmove_changes_at_cutoff(self):
        # Stockfish 19 after 5...a6 at 125 ms. The last three reported
        # depths were 13, 13 and 12. Be3 was absent from complete depth 12.
        _, worker, practice, errors, _ = self.launch('sicilian_cutoff')
        for token in 'e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6'.split():
            worker.position.push_san(token)
        snapshots = []
        worker.snapshot.connect(snapshots.append)
        worker.run()
        self.assertFalse(errors)
        self.assertEqual(len(snapshots), 1)
        result = snapshots[0]
        self.assertEqual([(line.san, line.depth, line.evaluation.cp) for line in result.lines],
                         [('Bg5', 12, 28), ('Nb3', 12, 23), ('h3', 12, 21)])
        self.assertEqual(result.evaluation.cp, 28)
        self.assertEqual(result.recommended.san, 'Be3')
        self.assertIsNone(result.recommended.evaluation)
        self.assertEqual([(row['san'], row['score']) for row in practice[0]],
                         [('Be3', '+0.41'), ('h3', '+0.28')])

    def test_missing_first_pv_does_not_combine_same_depth_searches(self):
        _, worker, results, errors, _ = self.launch('broken_sweep')
        snapshots = []
        worker.snapshot.connect(snapshots.append)
        worker.run()
        self.assertFalse(errors)
        self.assertEqual([line['uci'] for line in results[0]], ['e2e4', 'd2d4', 'c2c4'])
        self.assertEqual([line.evaluation.cp for line in snapshots[0].lines], [20, 10, 0])
        self.assertEqual(snapshots[0].evaluation.text, '+0.2')

    def test_contradictory_mate_report_does_not_reach_either_view(self):
        session, worker, results, errors, _ = self.launch('impossible_mate')
        snapshots = []
        worker.snapshot.connect(snapshots.append)
        worker.run()
        self.assertFalse(errors)
        self.assertEqual(results[0][0]['uci'], 'e2e4')
        self.assertEqual(results[0][0]['score'], 'No evaluation')
        self.assertIsNone(snapshots[0].evaluation)
        self.assertIsNone(snapshots[0].recommended.evaluation)
        child = session.engine
        session.close()
        self.assertEqual(child.returncode.result(timeout=3), 0)

    def test_mate_outside_partial_sweep_is_visible(self):
        _, worker, results, errors, _ = self.launch('mate_outside_pv')
        worker.position = chess.Board('7k/8/5KQ1/8/8/8/8/8 w - - 0 50')
        snapshots = []
        worker.snapshot.connect(snapshots.append)
        worker.run()
        self.assertFalse(errors)
        self.assertEqual(results[0][0]['uci'], 'g6g7')
        self.assertEqual(snapshots[0].lines[0].san, 'Qg7#')
        self.assertEqual(snapshots[0].evaluation.text, 'M1')
        self.assertEqual(snapshots[0].lines[0], snapshots[0].recommended)

    def test_crash_is_reported_without_suggestions_and_session_recovers(self):
        session, worker, results, errors, _ = self.launch('crash')
        worker.run()
        self.assertEqual(len(errors), 1)
        self.assertFalse(results)
        next_command = [*worker.executable[:-2], 'normal', '']
        retry = Analyzer(chess.Board(), next_command, 0.1, session)
        retry.variations.connect(results.append)
        retry.run()
        self.assertEqual(results[0][0]['uci'], 'e2e4')

    def test_handshake_and_bestmove_timeouts(self):
        for mode, stage in (('startup_stall', 'uci'), ('ready_stall', 'isready'), ('stall', 'go')):
            with self.subTest(mode=mode):
                session, worker, results, errors, path = self.launch(mode)
                session.timeout = 1
                start = time.monotonic()
                with warnings.catch_warnings(record=True) as captured:
                    warnings.simplefilter('always', ResourceWarning)
                    worker.run()
                    gc.collect()
                self.assertFalse([w for w in captured if issubclass(w.category, ResourceWarning)])
                self.assertLess(time.monotonic() - start, 6)
                self.assertEqual(errors, ['Engine response timed out.'])
                self.assertFalse(results)
                self.assertIsNone(session.engine)
                # A slow launch must not pass as a successful bestmove timeout test.
                self.assertEqual(path.read_text(encoding='ascii'), stage)

    def test_quit_fallback_reaps_process(self):
        session, worker, results, errors, _ = self.launch('quit_stall')
        worker.run()
        self.assertFalse(errors)
        child = session.engine
        started = time.monotonic()
        session.close()
        self.assertIsNotNone(child.returncode.result(timeout=3))
        self.assertLess(time.monotonic() - started, 3)
        self.assertIsNone(session.engine)
        session.close()

    def test_cancel_stops_search_and_drops_delayed_success(self):
        for mode in ('stop', 'stall'):
            with self.subTest(mode=mode):
                session, worker, results, errors, path = self.launch(mode)
                worker.start()
                try:
                    deadline = time.monotonic() + 6
                    while not path.exists() and time.monotonic() < deadline:
                        time.sleep(0.01)
                    self.assertTrue(path.exists())
                    child = session.engine
                    worker.requestInterruption()
                    self.assertTrue(worker.wait(3000))
                    self.app.processEvents()
                    self.assertFalse(results)
                    self.assertFalse(errors)
                    session.close()
                    self.assertIsNotNone(child.returncode.result(timeout=3))
                finally:
                    if worker.isRunning():
                        session.engine.close()
                        self.assertTrue(worker.wait(12000))
