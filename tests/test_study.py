"""Recorded game semantics, saved sessions and deterministic legal playouts."""

import json
import unittest
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from unittest.mock import patch

import chess

from game_history import GameHistory
from notation import MAX_BYTES, MAX_COMMENT, MAX_GAMES, export_pgn, parse_history, parse_pgn
from positions import MAX_COUNTER, legal_move, parse_fen
from storage import atomic_write, read_text
from study import Study
from study_files import open_study, save_study

GAMES = r"""[Event "Açılış \"A\" \\ Analysis"]
[White "Ada"]
[Black "Deniz"]
[Result "*"]

{Opening} 1.e4! {Centre} ( {Alternative} 1.d4 d5 (1... Nf6 $2) 2.c4 ) e5
2.Nf3 ; King knight
2... Nc6 *

[Event "Mate"]
[Result "0-1"]

1. f3 e5 2. g4 Qh4# 0-1
"""


class NotationTests(unittest.TestCase):
    def test_header_budget_includes_defaults_on_export(self):
        headers = ''.join(f'[Test{i} "ok"]' for i in range(121))
        pgn = export_pgn(parse_pgn(headers + ' *'))
        self.assertEqual(len(parse_pgn(pgn)[0].headers), 128)
        with self.assertRaises(ValueError):
            parse_pgn(headers + '[Extra "overflow"] *')

    def test_counter_boundary_depends_on_mover(self):
        board = chess.Board()
        board.fullmove_number = MAX_COUNTER
        study = Study.from_board(board)
        study.play('e4')
        self.assertEqual(Study.from_session(study.session()).fen, study.fen)
        self.assertFalse(study.board.turn)
        for move in ('e5', 'e7e5'):
            with self.assertRaises(ValueError):
                legal_move(study.board, move)
        self.assertEqual(study.board.fullmove_number, MAX_COUNTER)

    def test_direct_input_requires_consistent_san_capture_marker(self):
        board = chess.Board()
        for invalid in ('Nxf3', 'exe4', 'Ng1xf3'):
            with self.assertRaises(ValueError):
                legal_move(board, invalid)
        board.push_san('e4')
        board.push_san('d5')
        with self.assertRaises(ValueError):
            legal_move(board, 'ed5')
        self.assertEqual(legal_move(board, 'exd5'), legal_move(board, 'e4d5'))

    def test_multiple_games_escapes_comments_annotations_and_nested_variations(self):
        games = parse_pgn('\ufeff% ignored line\n' + GAMES.replace('\n', '\r\n'))
        for current in (games, parse_pgn(export_pgn(games))):
            self.assertEqual(len(current), 2)
            game, mate = current
            self.assertEqual(game.headers['Event'], 'Açılış "A" \\ Analysis')
            self.assertEqual(game.comment, 'Opening')
            self.assertEqual(game[0].comment, 'Centre')
            self.assertEqual(game[0].nags, {1})
            self.assertEqual(game[1].starting_comment, 'Alternative')
            self.assertEqual(game[1][1].nags, {2})
            self.assertEqual(game[0][0][0].comment, 'King knight')
            self.assertEqual([m.uci() for m in game.mainline_moves()], ['e2e4', 'e7e5', 'g1f3', 'b8c6'])
            self.assertTrue(mate.end().board().is_checkmate())
            self.assertEqual(mate.headers['Result'], '0-1')
        self.assertEqual(export_pgn(parse_pgn(export_pgn(games))), export_pgn(games))

    def test_custom_positions_special_moves_and_black_start(self):
        for fen, san, expected in (
            ('r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1', '1. 0-0 0-0-0', ['e1g1', 'e8c8']),
            ('7k/8/8/3pP3/8/8/8/K7 w - d6 0 9', '9.exd6', ['e5d6']),
            ('7k/P7/8/8/8/8/8/7K w - - 0 1', '1.a8=N', ['a7a8n']),
            ('7k/8/8/8/8/8/1p6/R6K b - - 0 27', '27...bxa1N', ['b2a1n']),
        ):
            with self.subTest(san=san):
                games = parse_pgn(f'[SetUp "1"]\n[FEN "{fen}"]\n{san} *')
                game = parse_pgn(export_pgn(games))[0]
                self.assertEqual(game.board().fen(en_passant='fen'), fen)
                self.assertEqual([m.uci() for m in game.mainline_moves()], expected)

    def test_import_retains_literal_uncapturable_ep_target(self):
        board = chess.Board()
        board.push_san('e4')
        fen = board.fen(en_passant='fen')
        self.assertNotEqual(fen, board.fen())
        study = Study.from_board(parse_fen(fen))
        self.assertEqual(study.fen, fen)
        self.assertEqual(Study(parse_pgn(study.pgn())).fen, fen)

    def test_no_silent_token_drops_or_invalid_pgn_state(self):
        invalid = (
            '',
            '  ',
            '1.',
            'unparseable',
            '1. e4 phantom e5 *',
            '1. e4 -- 2. Nf3 *',
            '1. e4# *',
            '1. e4 44... d5 *',
            '1. e4 {bad',
            '1. e4 }',
            '1. e4 () *',
            '1. e4 (1. d4 *',
            '1. e4 ) *',
            '(1. e4) *',
            '$1 *',
            '1.e4 $256 *',
            '1. e4 (1... d5) *',
            '1.e4 1... *',
            '1.e4 (1.d4 ()) *',
            '1. e4 ) e5',
            '1. e4 e5 3. Nc3 *',
            '1. e2e4 *',
            '1. Ne3 *',
            '1. exe4 *',
            '1. e4\x00 *',
            '1.f3 e5 2.g4 Qh4# 3. Kf2 *',
            '1.f3 e5 2.g4 Qh4# 1-0',
            '1.e4 e5 } *',
            '[Event "one"]',
            '[Variant "Fischerandom"]\n*',
            '[SetUp "1"]\n*',
            '[FEN "partial"] *',
            f'[SetUp "0"] [FEN "{chess.STARTING_FEN}"] *',
            '[Event "test"] [Event "test"] *',
            '[Result "1-0"]\n1.e4 0-1',
            '[Result "½"]\n1.e4',
            '[Event "x"] 1.e4 [Event "y"] 1. d4 *',
            '[Event "x]\n*',
            '1. e4 ; unsupported }\n*',
            '[Event "' + 'a' * 256 + '"] *',
            '{' + 'x' * (MAX_COMMENT + 1) + '} *',
            '1. e4 ' + '(1. d4 ' * 33 + ')' * 33 + ' *',
            '*\n' * (MAX_GAMES + 1),
            ' ' * (MAX_BYTES + 1),
            '1. e4 ' + 'x' * 64,
        )
        for value in invalid:
            with self.subTest(source=value[:75]), self.assertRaises(ValueError):
                parse_pgn(value)

    def test_history_reset_and_black_numbering(self):
        history = GameHistory()
        with TemporaryDirectory() as folder:
            first = chess.Board()
            first.push_san('e4')
            first.push_san('c5')
            history.record(first, 2, Path(folder))
            second = chess.Board('7k/3p4/8/4P3/8/8/8/K7 b - - 0 8')
            second.push_san('d5')
            second.push_san('exd6')
            history.record(second, 2, Path(folder))
            history.save()
            study = open_study(history.path)
            self.assertEqual(len(study.games), 2)
            study.end()
            self.assertEqual(study.board.fen(), first.fen())
            study.select(1)
            self.assertEqual(list(study.line()), [(1, '8... d5'), (2, '9. exd6')])
            study.end()
            self.assertEqual(study.board.fen(), second.fen())
            self.assertEqual(study.board.move_stack, second.move_stack)
        for bad in (
            '',
            '1. e4 *',
            '[Event "bad"]',
            'FEN: invalid\n1. e4',
            '1. e4\n\n1. d4 1-0',
            '1. e4\n\n' * (MAX_GAMES + 1),
        ):
            with self.subTest(value=bad[:25]), self.assertRaises(ValueError):
                parse_history(bad)


class NavigationTests(unittest.TestCase):
    def test_mainline_ply_count_is_relative_to_the_recorded_start(self):
        study = Study(
            parse_pgn(
                '[FEN "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 17"]\n'
                '[PlyCount "1"] [Termination "unterminated"] 17... e5 *'
            )
        )
        study.end()
        study.play('Nf3')
        self.assertEqual(study.board.fullmove_number, 18)
        self.assertEqual(study.game.headers['PlyCount'], '2')
        self.assertEqual(study.game.headers['Termination'], 'unterminated')
        self.assertEqual(study.game.headers['Result'], '*')

    def test_recorded_metadata_survives_a_branch_and_a_separate_continuation(self):
        study = Study(parse_pgn('[PlyCount "4"] [Termination "time forfeit"] 1.f3 e5 2.g4 Nf6 1-0'))
        original = dict(study.game.headers)
        study.seek(3)
        study.play('Qh4#')
        self.assertTrue(study.board.is_checkmate())
        self.assertEqual(dict(study.game.headers), original)
        study.seek(3)
        study.next(0)
        study.play('d4')
        self.assertEqual(study.index, 1)
        self.assertEqual(dict(study.games[0].headers), original)
        self.assertNotIn('PlyCount', study.game.headers)
        self.assertNotIn('Termination', study.game.headers)
        self.assertEqual(Study.from_session(study.session()).games[0].headers, study.games[0].headers)

    def test_automatic_draw_corrects_only_the_supplied_completion_tags(self):
        study = Study(parse_pgn('[PlyCount "0"] [Termination "unterminated"] *'))
        for move in ('Nf3', 'Nf6', 'Ng1', 'Ng8') * 4:
            study.play(move)
        self.assertTrue(study.board.is_fivefold_repetition())
        headers = Study.from_session(study.session()).game.headers
        self.assertEqual(
            (headers['PlyCount'], headers['Termination'], headers['Result']), ('16', 'normal', '1/2-1/2')
        )

    def test_imported_unfinished_marker_is_consistent_when_mate_is_already_on_the_board(self):
        study = Study(parse_pgn('[Termination "unterminated"] [Result "*"] 1.f3 e5 2.g4 Qh4# *'))
        self.assertEqual(study.game.headers['Result'], '0-1')
        self.assertEqual(study.game.headers['Termination'], 'normal')
        self.assertNotIn('PlyCount', study.game.headers)

    def test_branch_depth_limit_cannot_create_unreadable_session(self):
        rng = Random(421)
        study = Study()
        for index in range(33):
            main, alternative = rng.sample(list(study.board.legal_moves), 2)
            study.play(main.uci())
            study.previous()
            if index < 32:
                study.play(alternative.uci())
            else:
                saved = study.session()
                with self.assertRaises(ValueError):
                    study.play(alternative.uci())
                self.assertEqual(study.session(), saved)
        self.assertEqual(Study.from_session(study.session()).session(), saved)

    def test_branch_selection_back_and_forward_and_restore(self):
        study = Study(parse_pgn(GAMES))
        self.assertFalse(study.previous())
        study.next(1)
        study.next(1)
        self.assertFalse(study.next())
        self.assertEqual([m.uci() for m in study.board.move_stack], ['d2d4', 'g8f6'])
        study.flipped = True
        study.previous()
        reopened = Study.from_session(study.session())
        self.assertTrue(reopened.flipped)
        self.assertFalse(reopened.dirty)
        self.assertEqual(reopened.cursor, 1)
        self.assertEqual(reopened.chosen, 1)
        reopened.end()
        self.assertEqual(reopened.board.peek().uci(), 'g8f6')
        reopened.seek(1)
        reopened.play('d5')
        reopened.end()
        self.assertEqual(reopened.board.peek().uci(), 'c2c4')
        self.assertFalse(reopened.dirty)
        reopened.begin()
        reopened.play('e2e4')
        reopened.play('c5')
        self.assertTrue(reopened.dirty)
        self.assertEqual(reopened.board.peek().uci(), 'c7c5')
        self.assertEqual(reopened.game.end().board().peek().uci(), 'b8c6')
        reopened.select(1)
        reopened.end()
        self.assertTrue(reopened.board.is_checkmate())
        with self.assertRaises(ValueError):
            reopened.play('Kf2')

    def test_play_from_resignation_preserves_record_and_repetition(self):
        study = Study(parse_pgn('1.Nf3 Nf6 2.Ng1 Ng8 3.Nf3 Nf6 4.Ng1 Ng8 1-0'))
        study.end()
        self.assertTrue(study.board.is_repetition(3))
        study.play('d4')
        self.assertEqual(len(study.games), 2)
        self.assertEqual(study.index, 1)
        self.assertEqual(study.games[0].headers['Result'], '1-0')
        self.assertEqual(study.games[1].headers['Result'], '*')
        self.assertEqual(study.cursor, 9)
        self.assertEqual(study.move_count, 17)
        study.previous()
        self.assertTrue(study.board.is_repetition(3))

    def test_automatic_draw_survives_full_round_trip(self):
        study = Study()
        for move in ('Nf3', 'Nf6', 'Ng1', 'Ng8') * 4:
            study.play(move)
        self.assertTrue(study.board.is_fivefold_repetition())
        self.assertEqual(study.game.headers['Result'], '1/2-1/2')
        restored = Study.from_session(study.session())
        self.assertTrue(restored.board.is_fivefold_repetition())
        self.assertEqual(study.fen, restored.fen)
        self.assertEqual(study.board.move_stack, restored.board.move_stack)
        self.assertEqual(Study.from_board(study.board).fen, study.fen)
        with self.assertRaises(ValueError):
            restored.play('d4')

    def test_invalid_navigation_and_moves_are_atomic(self):
        study = Study(parse_pgn(GAMES))
        study.next()
        before = study.session()
        for method, arg in (
            (study.seek, -1),
            (study.seek, 5),
            (study.select, True),
            (study.select, 4),
            (study.play, 'noop'),
            (study.next, 40),
        ):
            with self.subTest(value=arg), self.assertRaises(ValueError):
                method(arg)
            self.assertEqual(study.session(), before)
        with self.assertRaises(ValueError):
            Study([])

    def test_saved_session_rejects_injection_and_invalid_cursor(self):
        payload = json.loads(Study(parse_pgn(GAMES)).session())
        for changed in (
            {'game': False},
            {'flipped': 1},
            {'cursor': 1},
            {'format': 2},
            {'route': [False]},
            {'route': [3]},
            {'route': '0'},
            {'route': [0] * 9},
            {'pgn': 1},
            {'pgn': '1. a3 phantom *'},
            {'engine': 'untrusted.exe'},
        ):
            with self.subTest(values=changed), self.assertRaises(ValueError):
                Study.from_session(json.dumps({**payload, **changed}))
        for malformed in ('[', 'null', '{"game":3,"game":0}', '[' * 2000 + ']' * 2000):
            with self.assertRaises(ValueError):
                Study.from_session(malformed)

    def test_deterministic_random_legal_games_round_trip(self):
        rng = Random(795)
        for sample in range(12):
            board = chess.Board()
            study = Study()
            expected = [board.fen(en_passant='fen')]
            for i in range(40):
                if board.is_game_over():
                    break
                move = rng.choice(list(board.legal_moves))
                study.play(board.san(move) if i % 2 else move.uci())
                board.push(move)
                expected.append(board.fen(en_passant='fen'))
                self.assertEqual(study.fen, expected[-1])
            restored = Study(parse_pgn(study.pgn()))
            for ply, fen in enumerate(expected):
                restored.seek(ply)
                self.assertEqual(restored.fen, fen, (sample, ply))
            self.assertEqual(restored.board.move_stack, board.move_stack)
            self.assertEqual(restored.board.outcome(), board.outcome())


class FileTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))

    def test_checkmate_refreshes_optional_metadata_in_both_saved_formats(self):
        study = Study(
            parse_pgn(
                '[Result "*"] [PlyCount "3"] [Termination "unterminated"] [Annotator "Öğrenci"]\n'
                '1. f3 e5 2. g4 *'
            )
        )
        study.end()
        study.play('Qh4#')
        for suffix in ('.pgn', '.sfo'):
            with self.subTest(suffix=suffix):
                target = self.folder / ('finished' + suffix)
                save_study(study, target)
                restored = open_study(target)
                restored.end()
                self.assertTrue(restored.board.is_checkmate())
                headers = restored.game.headers
                self.assertEqual(headers['Annotator'], 'Öğrenci')
                self.assertEqual(
                    (headers['PlyCount'], headers['Termination'], headers['Result']), ('4', 'normal', '0-1')
                )

    def test_atomic_sessions_pgn_and_fen_under_unicode_path(self):
        study = Study(parse_pgn(GAMES))
        study.play('d4')
        study.play('g6')
        for suffix in ('.fen', '.sfo', '.pgn'):
            path = self.folder / 'Tahta çalışması' / ('Oyun' + suffix)
            save_study(study, path)
            restored = open_study(path)
            if suffix == '.fen':
                self.assertTrue(study.dirty)
                self.assertEqual(restored.fen, study.fen)
            else:
                self.assertFalse(study.dirty)
                self.assertEqual(restored.pgn(), study.pgn())
            if suffix == '.sfo':
                self.assertEqual(restored.session(), study.session())
            save_study(study, path)
        self.assertEqual(len(list(path.parent.iterdir())), 3)

    def test_bounded_file_types(self):
        path = self.folder / 'bad.pgn'
        path.write_bytes(b'\xff')
        with self.assertRaisesRegex(ValueError, 'UTF-8'):
            open_study(path)
        with self.assertRaises(ValueError):
            read_text(path, 0)
        with self.assertRaises(ValueError):
            open_study(path.with_suffix('.zip'))
        with self.assertRaises(ValueError):
            save_study(Study(), path.with_suffix('.txt'))
        with self.assertRaises(OSError):
            atomic_write(self.folder, 'blocked')

    def test_failed_writes_do_not_discard_prior_file_or_clear_dirty_flag(self):
        path = self.folder / 'existing.sfo'
        path.write_text('previous', encoding='utf-8')
        study = Study()
        study.play('e4')
        for failure in ('open', 'short', 'commit'):
            with patch('storage.QSaveFile') as save_file:
                file = save_file.return_value
                file.open.return_value = failure != 'open'
                file.write.side_effect = lambda data, case=failure: 1 if case == 'short' else len(data)
                file.commit.return_value = False
                file.errorString.return_value = 'locked'
                with self.assertRaisesRegex(OSError, 'locked'):
                    save_study(study, path)
                self.assertTrue(study.dirty)
                self.assertEqual(path.read_text(), 'previous')
                file.setDirectWriteFallback.assert_called_once_with(False)
                if failure == 'short':
                    file.cancelWriting.assert_called_once()
                    file.commit.assert_not_called()
