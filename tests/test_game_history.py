import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import chess

from game_history import GameHistory


class GameHistoryTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.directory = Path(folder.name)
        self.history = GameHistory()

    def record(self, board, *moves):
        for move in moves:
            board.push_san(move)
        self.history.record(board, len(moves), self.directory)
        self.history.save()

    def test_complete_game_survives_reread_and_a_new_session(self):
        moves = 'e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6 O-O Be7 Re1 b5 Bb3 d6 c3 O-O'.split()
        board = chess.Board()
        for san in moves[:8]:
            self.record(board, san)
        board = chess.Board(board.fen())
        board.fullmove_number = 1  # A screen read cannot recover the game clock.
        for index in range(8, len(moves), 2):
            self.record(board, *moves[index:index + 2])
        expected = '1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 5. O-O Be7 6. Re1 b5 7. Bb3 d6 8. c3 O-O'
        saved = self.history.path
        self.assertEqual(self.history.text, expected)
        self.history = GameHistory()
        self.record(chess.Board(), 'd4')
        self.assertNotEqual(self.history.path, saved)
        self.assertEqual(saved.read_text(encoding='utf-8').strip(), expected)

    def test_unknown_interval_starts_a_new_section(self):
        self.record(chess.Board(), 'd4', 'd5')
        # Keep a rook on the board so the interval is playable. Bare kings
        # have already drawn and are tested separately below.
        later = chess.Board('7k/8/8/8/8/8/4K3/R7 b - - 0 1')
        initial = later.fen()
        self.record(later, 'Kg7')
        self.assertEqual(self.history.text, f'1. d4 d5\n\nFEN: {initial}\n1...Kg7')

    def test_paused_history_rejects_different_moves_even_with_the_same_six_fen_fields(self):
        first, other = chess.Board(), chess.Board()
        self.record(first, 'Nf3', 'Nf6', 'Ng1', 'Ng8')
        for move in ('Nc3', 'Nc6', 'Nb1', 'Nb8'):
            other.push_san(move)
        self.assertEqual(first.fen(), other.fen())
        self.history.pause()
        self.history.resume(other)
        self.history.resume(first)  # A failed comparison consumes the old link.
        self.assertIsNone(self.history.last_position)
        self.record(other, 'd4')
        self.assertEqual(self.history.text, f'1. Nf3 Nf6 2. Ng1 Ng8\n\nFEN: {first.fen()}\n3. d4')

    def test_paused_history_requires_the_same_root_and_clocks(self):
        for different_root in (False, True):
            with self.subTest(different_root=different_root):
                self.history = GameHistory()
                first = chess.Board()
                self.record(first, 'e4')
                other = chess.Board()
                if different_root:
                    other.halfmove_clock = 10
                other.push_san('e4')
                if different_root:
                    self.assertEqual(other.fen(), first.fen())
                else:
                    other.fullmove_number += 1
                self.history.pause()
                self.history.resume(other)
                self.assertIsNone(self.history.last_position)

    def test_repeated_pause_is_safe_and_an_explicit_reset_cannot_resume(self):
        board = chess.Board()
        self.record(board, 'e4')
        self.history.pause()
        self.history.pause()
        self.assertIsNone(self.history.last_position)
        self.history.resume(board)
        self.assertEqual(self.history.last_position.move_stack, board.move_stack)
        self.history.pause()
        self.history.end_section()
        self.history.resume(board)
        self.assertIsNone(self.history.last_position)

    def test_discontinuous_observations_cannot_resume_a_finished_game(self):
        self.record(chess.Board(), 'd4', 'd5')
        for fen, san in (
            ('7k/8/8/8/8/8/4K3/8 b - - 0 1', 'Kg7'),
            ('7k/8/8/8/8/8/R7/K7 w - - 150 80', 'Ra3'),
        ):
            with self.subTest(fen=fen), self.assertRaises(ValueError):
                self.record(chess.Board(fen), san)
            self.assertEqual(self.history.text, '1. d4 d5')
            self.assertEqual(self.history.path.read_text(encoding='utf-8'), '1. d4 d5\n')
            self.assertFalse(self.history.unsaved)

    def test_changed_rights_at_same_placement_start_a_section(self):
        for reason, initial, move, reply in (
            ('castling', chess.STARTING_FEN, 'Nf3', 'Nf6'),
            ('en passant', '7k/3p4/8/4P3/8/8/8/K7 b - - 0 8', 'd5', 'Kb2'),
        ):
            with self.subTest(reason=reason):
                self.history = GameHistory()
                board = chess.Board(initial)
                self.record(board, move)
                earlier = self.history.text
                reread = chess.Board(board.fen())
                reread.fullmove_number = 1
                if reason == 'castling':
                    reread.set_castling_fen('KQ')
                else:
                    self.assertTrue(reread.has_legal_en_passant())
                    reread.ep_square = None
                header = reread.fen()
                self.record(reread, reply)
                prefix = '1...' if board.turn == chess.BLACK else '1. '
                self.assertEqual(self.history.path.read_text().strip(),
                                 f'{earlier}\n\nFEN: {header}\n{prefix}{reply}')

    def test_failed_save_can_retry_without_duplicating_moves(self):
        blocked = self.directory / 'games'
        blocked.touch()
        board = chess.Board()
        board.push_san('e4')
        self.history.record(board, 1, blocked)
        with self.assertRaises(OSError):
            self.history.save()
        self.assertTrue(self.history.unsaved)
        blocked.unlink()
        self.record(board, 'e5')
        self.assertFalse(self.history.unsaved)
        self.assertEqual(self.history.path.read_text(encoding='utf-8'), '1. e4 e5\n')
