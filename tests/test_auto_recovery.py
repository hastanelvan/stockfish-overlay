"""Synthetic display input through the automatic controls, detector and timer."""

from unittest.mock import patch

import chess
from PySide6.QtWidgets import QCheckBox
from test_piece_copies import coordinate_board
from test_practice_overlay import PracticeHarness, example, render_svg

from recognition import State


def partial_castle(board, move, part):
    preview = board.copy(stack=False)
    direction = 1 if board.is_kingside_castling(move) else -1
    rook = move.from_square + (3 if direction == 1 else -4)
    if part == 'rook':
        preview.set_piece_at(move.from_square + direction, preview.remove_piece_at(rook))
    else:
        preview.set_piece_at(move.to_square, preview.remove_piece_at(move.from_square))
        if part == 'lift':
            preview.remove_piece_at(rook)
    return preview


class RecoveryFlowTests(PracticeHarness):
    def test_compact_controls_and_correction_in_both_languages(self):
        w = self.window
        w.show()

        def check_layout(limit):
            self.app.processEvents()
            self.assertLessEqual(w.width(), 440)
            self.assertLessEqual(w.height(), limit)
            self.assertEqual(w.centralWidget().horizontalScrollBar().maximum(), 0)
            self.assertNotEqual(w.start_button.isVisible(), w.stop_button.isVisible())
            self.assertTrue(w.settings_button.isVisible())
            self.assertTrue(w.evaluation_bar.isVisible())
            for box in w.findChildren(QCheckBox):
                if box.isVisible():
                    self.assertGreaterEqual(box.width(), box.sizeHint().width(), box.text())

        for _ in range(2):
            check_layout(400)
            self.assertFalse(w.move_history.isVisible())
            w.settings_button.click()
            check_layout(600)
            self.assertTrue(w.move_history.isVisible())
            self.assertTrue(w.only_bottom.isVisible())
            w.settings_button.click()
            w.language.toggle_button.click()
        w.display_source.activated.emit(0)
        w.timer.stop()
        self.locate(render_svg(chess.Board()))
        self.observe(render_svg(chess.Board()))
        for text in ('Re-detect', 'Yeniden algıla'):
            check_layout(230)
            self.assertTrue(w.redetect_button.isVisible())
            self.assertEqual(w.redetect_button.text(), text)
            self.assertFalse(w.recovery_panel.isVisible())
            self.assertFalse(w.source_card.isVisible())
            w.language.toggle_button.click()
        w.stop_button.click()
        check_layout(230)
        w.new_game_button.click()
        b = chess.Board()
        for move in 'e4 c5 Nf3 d6'.split():
            b.push_san(move)
        self.start(coordinate_board(b, False))
        for _ in range(2):
            check_layout(500)
            self.assertTrue(w.resync_turn.isVisible())
            self.assertTrue(w.castling.isVisible())
            self.assertTrue(w.resync_button.isVisible())
            self.assertFalse(w.advanced_card.isVisible())
            w.language.toggle_button.click()

    def test_rejecting_invalid_saved_data_still_allows_a_configured_opening(self):
        self.settings.setValue('practice/lastGame', 'invalid')
        w = self.window = self.open_window()
        w.engine.setText(__file__)
        w.display_source.activated.emit(0)
        w.timer.stop()
        self.locate(render_svg(chess.Board()))
        self.observe(render_svg(chess.Board()))
        self.assertEqual(w.worker.position.fen(), chess.STARTING_FEN)
        self.assertFalse(w.history.text)

    def test_configured_first_game_start_and_early_move_on_reopen(self):
        w = self.window
        exe = self.home / 'selected.exe'
        exe.write_bytes(b'test input only')
        w.engine.setText(str(exe))
        w.show()
        w.display_source.activated.emit(0)
        self.assertTrue(w.running)
        w.timer.stop()
        board = chess.Board()
        self.locate(render_svg(board))
        self.observe(render_svg(board))
        self.assertEqual(w.worker.position.fen(), chess.STARTING_FEN)
        for san in ('e4', 'c5'):
            board.push_san(san)
            self.observe(render_svg(board))
            self.assertEqual(w.worker.position.move_stack, board.move_stack)
        self.assertEqual(w.history.text, '1. e4 c5')
        w.reopen.click()
        self.assertTrue(w.close())
        w = self.window = self.open_window()
        w.show()
        self.app.processEvents()
        self.assertTrue(w.running)
        w.timer.stop()
        self.assertTrue(w.display_confirmed)
        board = chess.Board()
        board.push_san('d4')
        frame = render_svg(board, True)
        self.locate(frame)
        self.observe(frame, 1)
        self.assertIsNone(w.worker)
        self.observe(frame)
        self.assertEqual(w.worker.position.fen(), board.fen())
        self.assertTrue(w.tracker.black_bottom)
        board.push_san('d5')
        self.observe(render_svg(board, True))
        self.assertEqual(w.worker.position.move_stack, board.move_stack)
        self.assertEqual(w.history.text, '1. d4 d5')

    def test_explicitly_typed_engine_uses_the_selected_standard_opening(self):
        w = self.window
        w.engine.textEdited.emit(w.engine.text())
        self.start(render_svg(chess.Board()))
        self.assertEqual(w.worker.position.fen(), chess.STARTING_FEN)
        self.search.assert_called_once()

    def test_standard_start_is_bounded_and_can_be_disabled_for_a_replay(self):
        w = self.window
        board = chess.Board()
        for move in ('e4', 'c5', 'Nf3'):
            board.push_san(move)
        w.display_source.activated.emit(0)
        w.timer.stop()
        frame = coordinate_board(board, False)
        self.locate(frame)
        self.observe(frame)
        self.assertTrue(w.tracker.turn_assumed)
        self.assertFalse(w.tracker.board.castling_rights)
        self.search.assert_not_called()
        w.stop_button.click()
        w.standard_start.click()
        self.assertTrue(w.close())
        w = self.window = self.open_window()
        self.assertFalse(w.standard_start.isChecked())
        w.engine.setText(__file__)
        w.display_source.activated.emit(0)
        w.timer.stop()
        frame = render_svg(chess.Board())
        self.locate(frame)
        self.observe(frame)
        self.assertTrue(w.tracker.turn_assumed)
        self.assertEqual(w.state, State.CONFIRM)
        self.search.assert_not_called()

    def test_redetect_after_long_gap_starts_section_and_keeps_history(self):
        w = self.window
        w.display_source.activated.emit(0)
        w.timer.stop()
        board = chess.Board()
        self.locate(render_svg(board))
        self.observe(render_svg(board))
        for move in ('e4', 'e5', 'Nf3', 'Nc6'):
            board.push_san(move)
            self.observe(render_svg(board))
        old, log = w.worker, w.history.text
        for move in ('Bb5', 'a6', 'Ba4', 'Nf6', 'O-O'):
            board.push_san(move)
        frame = coordinate_board(board, False)
        self.observe(frame, 5)
        self.assertFalse(w.overlay.isVisible())
        self.assertEqual(w.history.text, log)
        requests = self.search.call_count
        previous = w.locator_generation
        w.redetect_button.click()
        self.assertGreater(w.locator_generation, previous)
        self.assertIsNone(w.region)
        self.locate(frame)
        self.observe(frame, 5)
        self.assertEqual(w.tracker.board.board_fen(), board.board_fen(), w.status.text())
        self.assertEqual(w.tracker.castling_options, 'kq')
        self.assertTrue(w.tracker.turn_assumed)
        self.assertTrue(w.en_passant.isHidden())
        self.assertTrue(w.recovery_panel.isChecked())
        self.assertEqual(w.history.text, log)
        self.assertEqual(self.search.call_count, requests)
        w.resync_turn.setCurrentIndex(2)
        w.castling.setText('kq')
        with patch.object(w, '_screenshot', return_value=frame):
            w.resync_button.click()
        self.observe(frame, 3)
        self.assertEqual(w.worker.position.fen().split()[:4], board.fen().split()[:4])
        self.assertFalse(w.worker.position.move_stack)
        self.assertTrue(w.tracker.partial_state)
        self.assertIn('Current segment', w.turn_label.text())
        old.snapshot.emit(example(old.position, ('f1b5',), (99,)))
        self.assertIsNone(w.overlay.snapshot)
        w.worker.snapshot.emit(example(w.worker.position, ('f8e7',), (17,)))
        self.assertTrue(w.overlay.isVisible())
        board.push_san('Be7')
        self.observe(coordinate_board(board, False))
        self.assertEqual(w.history.text.split('\n\n')[0], log)
        self.assertTrue(w.history.text.endswith('1...Be7'))
        self.assertEqual(w.history.path.read_text().strip(), w.history.text)
        self.assertEqual(len(w.worker.position.move_stack), 1)

    def test_resume_from_blocked_path_uses_current_position_without_fabricating_plies(self):
        w = self.window
        w.new_game_button.click()
        self.start(render_svg(chess.Board()))
        board = chess.Board()
        board.push_san('d4')
        self.observe(render_svg(board))
        # A different, valid preview cannot authorize the new path.
        other = board.copy()
        other.push_san('d5')
        self.observe(render_svg(other), 1)
        board.push_san('Nf6')
        frame = coordinate_board(board, False)
        self.observe(frame, 3)
        self.assertTrue(w.recovery_needed)
        self.assertFalse(w.overlay.isVisible())
        w.stop_button.click()
        self.assertIsNone(w.paused_game.identity)
        self.start(frame)
        self.observe(frame, 3)
        self.assertEqual(w.history.text, '1. d4')
        self.assertFalse(w.correction_blocked)
        self.assertEqual(w.tracker.board.board_fen(), board.board_fen())
        self.assertTrue(w.recovery_panel.isChecked())
        w.resync_turn.setCurrentIndex(1)
        w.castling.setText('KQkq')
        with patch.object(w, '_screenshot', return_value=frame):
            w.resync_button.click()
        self.observe(frame, 3)
        self.assertEqual(w.state, State.READY)
        self.assertEqual(w.worker.position.fen().split()[:4], board.fen().split()[:4])
        self.assertFalse(w.worker.position.move_stack)

    def test_redetect_uncaches_same_frame_and_retries_failed_engine_once(self):
        w = self.window
        w.new_game_button.click()
        board = chess.Board()
        frame = render_svg(board)
        self.start(frame)
        old = w.worker
        old.failure.emit('test error')
        self.assertFalse(w.retry_engine.isHidden())
        self.assertFalse(w.overlay.isVisible())
        w.redetect_button.click()
        self.locate(frame)
        self.observe(frame, 1)
        self.search.assert_called_once()
        self.observe(frame, 3)
        self.assertEqual(self.search.call_count, 2)
        self.assertTrue(w.retry_engine.isHidden())
        old.snapshot.emit(example(board))
        self.assertIsNone(w.overlay.snapshot)
        w.worker.snapshot.emit(example(board))
        self.assertTrue(w.overlay.isVisible())
        for _ in range(3):
            w.diagnose('REDETECT')
        log = (self.home / 'tracking.log').read_text()
        self.assertEqual(log.count('REDETECT'), 1)
        self.assertIn('ENGINE_ERROR', log)
        self.assertNotIn('test error', log)
        self.assertNotIn(board.board_fen(), log)

    def test_redetect_redisplays_only_the_remaining_question(self):
        w = self.window
        board = chess.Board()
        for san in 'd4 d5 Nf3 Nf6 e3'.split():
            board.push_san(san)
        frame = coordinate_board(board, True)
        self.start(frame)
        w.resync_turn.setCurrentIndex(2)
        with patch.object(w, '_screenshot', return_value=frame):
            w.resync_button.click()
        self.observe(frame)
        w.redetect_button.click()
        self.locate(frame)
        self.observe(frame, 3)
        self.assertFalse(w.tracker.turn_assumed)
        self.assertFalse(w.tracker.board.turn)
        self.assertTrue(w.recovery_panel.isChecked())
        self.assertTrue(w.resync_turn.isHidden())
        self.assertFalse(w.castling.isHidden())
        self.search.assert_not_called()

    def castle_start(self, flip, rights='KQkq'):
        board = chess.Board(f'r3k2r/pppppppp/8/8/8/8/PPPPPPPP/R3K2R w {rights} - 0 1')
        w = self.window
        w.new_game_button.click()
        w.auto_orientation.setChecked(False)
        w.black_bottom.setChecked(flip)
        w.resync_turn.setCurrentIndex(1)
        w.castling.setText(rights)
        w.only_bottom.setChecked(True)
        self.start(render_svg(board, flip))
        self.assertEqual(w.worker.position.fen(), board.fen())
        return board

    def test_castles_in_both_directions_with_partial_frames_and_followup(self):
        w = self.window
        for flip in (False, True):
            for notation in (('O-O', 'O-O-O'), ('O-O-O', 'O-O')):
                with self.subTest(flip=flip, notation=notation):
                    board = self.castle_start(flip)
                    for san, part in zip(notation, ('rook', 'king'), strict=True):
                        move = board.parse_san(san)
                        old = w.worker
                        old.snapshot.emit(example(board, (move.uci(),), (30,)))
                        before = w.history.text
                        calls = self.search.call_count
                        self.observe(render_svg(partial_castle(board, move, part), flip), 2)
                        self.assertEqual(w.tracker.board.move_stack, board.move_stack)
                        self.assertEqual(w.history.text, before)
                        self.assertIsNone(w.overlay.snapshot)
                        self.assertTrue(w.overlay.pending)
                        if part == 'king':
                            self.observe(render_svg(partial_castle(board, move, 'lift'), flip), 1)
                        board.push(move)
                        frame = render_svg(board, flip)
                        self.observe(frame, 1)
                        self.assertEqual(self.search.call_count, calls)
                        self.observe(frame, 3)
                        self.assertEqual(w.worker.position.fen(), board.fen(), w.status.text())
                        self.assertEqual(w.worker.position.move_stack, board.move_stack)
                        self.assertEqual(w.tracker.board.castling_xfen(), board.castling_xfen())
                        self.assertEqual(self.search.call_count, calls + 1)
                        old.snapshot.emit(example(old.position, (move.uci(),), (90,)))
                        self.assertIsNone(w.overlay.snapshot)
                        w.worker.snapshot.emit(example(board, (next(iter(board.legal_moves)).uci(),), (24,)))
                        self.assertEqual(w.overlay.snapshot.fen, board.fen())
                        self.assertTrue(w.overlay.isVisible())
                        self.assertEqual(bool(w.overlay.moves), board.turn != flip)
                    board.push_san('a3')
                    self.observe(render_svg(board, flip))
                    self.assertEqual(w.worker.position.move_stack, board.move_stack)
                    self.assertEqual(w.history.text.splitlines()[-1], f'1. {notation[0]} {notation[1]} 2. a3')
                    w.stop_button.click()

    def test_castle_after_cover_and_pause_keeps_verified_rights(self):
        w = self.window
        board = self.castle_start(True)
        move = board.parse_san('O-O')
        partial = render_svg(partial_castle(board, move, 'king'), True)
        self.observe(partial, 1)
        self.observe(partial * 0, 1)
        w.stop_button.click()
        board.push(move)
        self.start(render_svg(board, True))
        self.assertEqual(w.worker.position.move_stack, [move])
        self.assertEqual(w.worker.position.castling_xfen(), 'kq')
        self.assertEqual(w.state, State.READY)

    def test_redetect_during_a_stalled_castle_does_not_split_the_game(self):
        w = self.window
        for part, highlighted in (('rook', True), ('king', False)):
            with self.subTest(part=part):
                w.trust_highlights.setChecked(highlighted)
                board = self.castle_start(False)
                move = board.parse_san('O-O')
                partial = render_svg(partial_castle(board, move, part), lastmove=move if highlighted else None)
                calls = self.search.call_count
                w.redetect_button.click()
                self.locate(partial)
                self.observe(partial, 7)
                self.assertEqual(w.tracker.board.fen(), board.fen())
                self.assertFalse(w.history.text)
                self.assertEqual(self.search.call_count, calls)
                board.push(move)
                self.observe(render_svg(board, lastmove=move), 3)
                self.assertEqual(w.worker.position.fen(), board.fen())
                self.assertEqual(w.worker.position.move_stack, [move])
                self.assertEqual(w.history.text.splitlines()[-1], '1. O-O')
                self.assertEqual(self.search.call_count, calls + 1)
                w.stop_button.click()

    def test_castle_accepts_previous_marks_only_during_animation(self):
        w = self.window
        board = chess.Board()
        for san in 'e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6 O-O Be7 Re1'.split():
            board.push_san(san)
        w.trust_highlights.setChecked(True)
        w.auto_orientation.setChecked(False)
        w.castling.setText('kq')
        old = board.peek()
        self.start(render_svg(board, lastmove=old))
        move = board.parse_san('O-O')
        self.observe(render_svg(partial_castle(board, move, 'king'), lastmove=old), 1)
        board.push(move)
        self.observe(render_svg(board, lastmove=move), 3)
        self.assertEqual(w.worker.position.move_stack, [move], w.status.text())
        self.assertFalse(w.worker.position.castling_rights)
        calls = self.search.call_count
        self.observe(render_svg(board, lastmove=old), 2)
        self.assertFalse(w.last_capture_ok)
        self.assertFalse(w.overlay.isVisible())
        self.assertEqual(self.search.call_count, calls)

    def test_ordinary_rook_move_settles_and_lost_right_does_not_return(self):
        w = self.window
        board = self.castle_start(False)
        board.push_san('Rf1')
        self.observe(render_svg(board), 5)
        self.assertEqual(w.worker.position.move_stack, board.move_stack)
        self.assertEqual(w.worker.position.castling_xfen(), 'Qkq')
        w.stop_button.click()
        board = self.castle_start(False, 'Qkq')
        illegal = board.copy()
        illegal.set_castling_fen('KQkq')
        illegal.push_san('O-O')
        calls = self.search.call_count
        self.observe(render_svg(illegal), 4)
        self.assertEqual(w.tracker.board.fen(), board.fen())
        self.assertFalse(w.overlay.moves)
        self.assertEqual(self.search.call_count, calls)
