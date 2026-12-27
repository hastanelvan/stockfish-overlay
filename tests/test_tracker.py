import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from xml.etree import ElementTree as ET

import chess
import chess.svg
import numpy as np
from PySide6.QtCore import QByteArray
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

from tracker import BoardTracker, CalibrationError


def render(board, flipped=False, highlighted=()):
    image = np.zeros((480,480,3), dtype=np.uint8)
    for i in range(64):
        row,col=divmod(i,8)
        square=chess.square(7-col,row) if flipped else chess.square(col,7-row)
        tile=image[row*60:(row+1)*60,col*60:(col+1)*60]
        tile[:]=[180,190,170] if (row+col)%2==0 else [85,110,90]
        if square in highlighted:
            tile[:]=[150,170,60]
        piece=board.piece_at(square)
        if piece:
            color=235 if piece.color else 12
            tile[16:47,22:38]=color
            # Each type has an asymmetric silhouette.
            tile[13:18+piece.piece_type*3,12:24]=color
            tile[37:46,30:40+piece.piece_type*2]=color
    return image


class TrackerTests(unittest.TestCase):
    def test_recognized_pawn_files_require_a_possible_capture(self):
        impossible = chess.Board('rnbqkbnr/pppppppp/8/8/8/1P6/1PPPPPPP/R1BQKBNR w - - 0 23')
        for flipped in (False, True):
            with self.subTest(flipped=flipped), self.assertRaises(CalibrationError):
                BoardTracker(render_svg(impossible, flipped), flipped, turn=True)
        board = chess.Board()
        for san in ('a4', 'b5', 'axb5'):
            board.push_san(san)
        for flipped in (False, True):
            tracker = BoardTracker(render_svg(board, flipped), flipped, turn=False)
            self.assertEqual(tracker.board.board_fen(), board.board_fen())

    def test_recognized_promotions_require_a_missing_pawn(self):
        for flipped in (False, True):
            impossible = chess.Board('7k/8/8/8/8/8/PPPPPPPP/KQQ5 w - - 0 30')
            with self.subTest(flipped=flipped), self.assertRaises(CalibrationError):
                BoardTracker(render_svg(impossible, flipped), flipped, turn=True)
            possible = chess.Board('7k/8/8/8/8/8/PPP1PPPP/KQQ5 w - - 0 30')
            tracker = BoardTracker(render_svg(possible, flipped), flipped, turn=True)
            self.assertEqual(tracker.board.board_fen(), possible.board_fen())

    def advance(self, tracker, board, uci, flipped=False):
        board.push_uci(uci)
        image=render(board,flipped)
        self.assertIsNone(tracker.observe(image))
        result=tracker.observe(image)
        self.assertIsNotNone(result)
        self.assertTrue(result.moves, result.message)
        self.assertEqual(tracker.board.fen(),board.fen())

    def test_orientation_candidates_share_one_read_but_frames_vote_separately(self):
        board = chess.Board()
        first = render_svg(board, flipped=True)
        with patch.object(BoardTracker, '_classify', autospec=True, side_effect=BoardTracker._classify) as read:
            tracker = BoardTracker(first, None)
            self.assertTrue(tracker.black_bottom)
            self.assertEqual(read.call_count, 1)
            tracker.resync(render_svg(board))
            self.assertFalse(tracker.black_bottom)
            self.assertEqual(read.call_count, 2)
            board.push_san('e4')
            frame = render_svg(board, flipped=True)
            self.assertIsNone(tracker.observe(frame))
            self.assertEqual(read.call_count, 3)
            self.assertEqual(tracker.observe(frame).moves, ['e2e4'])
            self.assertTrue(tracker.black_bottom)
            self.assertEqual(read.call_count, 4)
            self.assertEqual(tracker.board.fen(), board.fen())

    def test_orientation_selection_keeps_prepared_references_until_theme_change(self):
        board = chess.Board()
        opening = render_svg(board)
        with patch.object(BoardTracker, '_prepare_templates', autospec=True,
                          side_effect=BoardTracker._prepare_templates) as prepare:
            view = BoardTracker(opening, None, remember_theme=False)
            self.assertEqual(prepare.call_count, 1)
            self.assertIsNone(view._cached_features)
            board.push_san('e4')
            image = render_svg(board)
            self.assertIsNone(view.observe(image))
            self.assertEqual(view.observe(image).moves, ['e2e4'])
            self.assertEqual(prepare.call_count, 1)
            view.change_templates(BoardTracker.learn_reference(render(chess.Board()), False))
            previous = prepare.call_count
            view.observe(render(board))
            self.assertEqual(prepare.call_count, previous + 1)
            self.assertTrue(view.last_position_matches)

    def test_only_identical_confirmed_frames_skip_recognition(self):
        board = chess.Board()
        image = render(board)
        tracker = BoardTracker(image)
        tracker.observe(image)
        with patch.object(tracker, 'features', wraps=tracker.features) as features:
            tracker.observe(image.copy())
            features.assert_not_called()

            # A single changed pixel in a reused input buffer must be checked.
            image[0, 0, 0] ^= 1
            tracker.observe(image)
            features.assert_called_once()
            self.assertTrue(tracker.last_position_matches)

            board.push_uci('e2e4')
            moved = render(board)
            self.assertIsNone(tracker.observe(moved))
            self.assertFalse(tracker.last_position_matches)
            # Returning to the original frame must break the candidate's streak.
            self.assertIsNone(tracker.observe(image))
            self.assertTrue(tracker.last_position_matches)
            self.assertIsNone(tracker.observe(moved))
            self.assertEqual(tracker.observe(moved).moves, ['e2e4'])
            features.reset_mock()
            self.assertIsNone(tracker.observe(moved.copy()))
            features.assert_not_called()

    def test_resync_discards_the_previous_confirmed_frame(self):
        board = chess.Board()
        original = render(board)
        tracker = BoardTracker(original)
        tracker.observe(original)
        board.push_uci('e2e4')
        tracker.resync(render(board), board.turn)
        tracker.observe(original)
        self.assertFalse(tracker.last_position_matches)
        self.assertEqual(tracker.board.board_fen(), board.board_fen())

    def test_capture_sequence_both_orientations(self):
        for flipped in (False,True):
            board = chess.Board()
            tracker = BoardTracker(render(board, flipped), flipped)
            for move in ['e2e4', 'd7d5', 'e4d5', 'd8d5', 'b1c3', 'd5e5', 'f1e2']:
                self.advance(tracker, board, move, flipped)

    def test_ambiguous_capture_source(self):
        initial = chess.Board()
        tracker = BoardTracker(render(initial))
        board = chess.Board('7k/8/2n1r3/3Q4/8/8/8/K7 w - - 0 1')
        tracker.board = board.copy()
        tracker.transition_cache.clear()
        self.advance(tracker, board, 'd5c6')

    def test_midgame_resync(self):
        tracker = BoardTracker(render(chess.Board()))
        board = chess.Board()
        for move in ['e2e4', 'd7d5', 'e4d5', 'd8d5']:
            board.push_uci(move)
        result = tracker.resync(render(board), board.turn, 'KQkq')
        self.assertEqual(result.board_fen(), board.board_fen())
        self.advance(tracker, result, 'b1c3')

    def test_underpromotion(self):
        tracker = BoardTracker(render(chess.Board()))
        board = chess.Board('7k/P7/8/8/8/8/8/7K w - - 0 1')
        tracker.board = board.copy()
        tracker.transition_cache.clear()
        self.advance(tracker, board, 'a7a8n')

    def test_promotion_waits_for_two_matching_piece_choices(self):
        tracker = BoardTracker(render(chess.Board()))
        board = chess.Board('7k/P7/8/8/8/8/8/7K w - - 0 1')
        tracker.resync(render(board), board.turn)
        preview = board.copy()
        preview.remove_piece_at(chess.A7)
        for piece_type in (chess.PAWN, chess.PAWN, chess.KNIGHT, chess.QUEEN):
            preview.set_piece_at(chess.A8, chess.Piece(piece_type, chess.WHITE))
            result = tracker.observe(render(preview))
            self.assertFalse(result and result.moves)
            self.assertEqual(tracker.board.fen(), board.fen())
        board.push_uci('a7a8q')
        result = tracker.observe(render(board))
        self.assertEqual(result.moves, ['a7a8q'])
        self.assertEqual(tracker.board.fen(), board.fen())

    def test_castling_and_en_passant(self):
        for fen, move in [
            ('r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1', 'e1g1'),
            ('7k/8/8/3pP3/8/8/8/7K w - d6 0 1', 'e5d6'),
        ]:
            tracker = BoardTracker(render(chess.Board()))
            board = chess.Board(fen)
            tracker.board = board.copy()
            tracker.transition_cache.clear()
            self.advance(tracker, board, move)

    def test_two_ply_catchup(self):
        board = chess.Board()
        tracker = BoardTracker(render(board))
        board.push_uci('e2e4')
        board.push_uci('e7e5')
        tracker.observe(render(board))
        result = tracker.observe(render(board))
        self.assertEqual(result.moves, ['e2e4', 'e7e5'])

    def test_catchup_cannot_identify_a_captured_promotion(self):
        board = chess.Board('1r5k/P7/8/8/8/8/8/7K w - - 0 1')
        tracker = BoardTracker(render_svg(board), turn=board.turn)
        initial = board.fen()
        for move in ('a7a8n', 'b8a8'):
            board.push_uci(move)
        image = render_svg(board)
        self.assertIsNone(tracker.observe(image))
        self.assertEqual(tracker.observe(image).moves, [])
        self.assertEqual(tracker.board.fen(), initial)
        self.assertFalse(tracker.last_position_matches)

    def test_black_special_moves_with_black_at_bottom(self):
        for fen, moves in (
            ('r3k2r/8/8/8/8/8/8/R3K2R b KQkq - 0 1', ('e8c8',)),
            ('7k/8/8/8/3p4/8/4P3/K7 w - - 0 1', ('e2e4', 'd4e3')),
            ('7k/8/8/8/8/8/1p6/R6K b - - 0 1', ('b2a1n',)),
        ):
            with self.subTest(moves=moves):
                board = chess.Board(fen)
                tracker = BoardTracker(
                    render_svg(board, flipped=True),
                    black_bottom=True,
                    turn=board.turn,
                    castling=board.castling_xfen(),
                )
                for uci in moves:
                    board.push_uci(uci)
                    image = render_svg(board, flipped=True)
                    self.assertIsNone(tracker.observe(image))
                    self.assertEqual(tracker.observe(image).moves, [uci])
                    self.assertEqual(tracker.board.fen(), board.fen())

    def test_highlight_and_animation(self):
        board = chess.Board()
        tracker = BoardTracker(render(board))
        self.assertIsNone(tracker.observe(render(board, highlighted=(chess.E2, chess.E4))))
        transient = render(board)
        transient[360:420, 240:300] = 100
        tracker.observe(transient)
        self.assertIsNone(tracker.observe(render(board)))
        self.assertEqual(tracker.board.fen(), board.fen())


class RobustnessTests(unittest.TestCase):
    def test_color_mismatch_retried_without_occupancy_change(self):
        board = chess.Board()
        tracker = BoardTracker(render(board))
        board.push_uci('e2e4')
        wrong = board.copy()
        wrong.set_piece_at(chess.E4, chess.Piece(chess.PAWN, chess.BLACK))
        tracker.observe(render(wrong))
        result = tracker.observe(render(wrong))
        self.assertFalse(result.moves)
        self.assertEqual(tracker.board.turn, chess.WHITE)
        # Correct image has exactly the same occupied squares: must retry anyway.
        for _ in range(6):
            result = tracker.observe(render(board))
            if result and result.moves:
                break
        self.assertEqual(tracker.board.fen(), board.fen())

    def test_resync_both_piece_colors_after_movement(self):
        board = chess.Board()
        tracker = BoardTracker(render(board))
        for move in ['e2e4', 'e7e5', 'g1f3', 'b8c6', 'f1c4', 'f8c5']:
            board.push_uci(move)
        result = tracker.resync(render(board, highlighted=(chess.F8, chess.C5)), board.turn, 'KQkq')
        self.assertEqual(result.board_fen(), board.board_fen())

    def test_small_dot_on_empty_square(self):
        board = chess.Board()
        tracker = BoardTracker(render(board))
        image=render(board)
        image[267:273,267:273]=25
        self.assertEqual(tracker.read(image),tracker.expected(board))


def render_svg(board, flipped=False, lastmove=None, lichess_marks=()):
    drawing = chess.svg.board(board, orientation=not flipped, coordinates=False,
                              size=480, lastmove=lastmove,
                              check=board.king(board.turn) if lichess_marks else None)
    if lichess_marks:
        svg = ET.fromstring(drawing)
        ns = '{http://www.w3.org/2000/svg}'
        # Chessground's check gradient reaches the farthest corner of the square.
        gradient = svg.find(f".//{ns}radialGradient[@id='check_gradient']")
        gradient.set('r', '70.71%')
        for stop, offset in zip(gradient, ('0%', '25%', '89%'), strict=True):
            stop.set('offset', offset)
        for square in lichess_marks:
            square_rect = next(r for r in svg.findall(ns+'rect')
                               if chess.square_name(square) in r.get('class', '').split())
            x, y = float(square_rect.get('x')), float(square_rect.get('y'))
            size = float(square_rect.get('width'))
            if board.piece_at(square):
                # Occupied capture targets get a translucent tint in the corners.
                ring = ET.SubElement(svg.find(ns+'defs'), ns+'radialGradient',
                                     {'id': 'dest-ring', 'r': '70.71%'})
                for level, opacity in [('80%', '0'), ('80%', '.3')]:
                    ET.SubElement(ring, ns+'stop', {'offset': level, 'stop-color': '#145500',
                                                   'stop-opacity': opacity})
                marker = ET.Element(ns+'rect', dict(square_rect.attrib, fill='url(#dest-ring)'))
            else:
                marker = ET.Element(ns+'circle', {'cx': str(x+size/2), 'cy': str(y+size/2),
                    'r': str(size*.22/2**.5), 'fill': '#14551e', 'opacity': '.5'})
            svg.insert(list(svg).index(square_rect)+1, marker)
        drawing = ET.tostring(svg, encoding='unicode')
    image = QImage(480, 480, QImage.Format.Format_RGB888)
    with QPainter(image) as painter:
        QSvgRenderer(QByteArray(drawing.encode())).render(painter)
    return np.frombuffer(image.constBits(), np.uint8).reshape(480, 480, 3).copy()


class ColdStartTests(unittest.TestCase):
    def test_lichess_check_capture_ring_and_legal_dots(self):
        for fen, marks in [
            ('6rk/5p2/8/8/8/8/7R/K7 b - - 0 1', (chess.G7, chess.G6, chess.H2)),
            ('k7/8/8/8/8/8/1r4R1/1K6 w - - 0 1', (chess.C1, chess.C2, chess.B2)),
        ]:
            board = chess.Board(fen)
            self.assertTrue(board.is_check())
            for flipped in (False, True):
                image = render_svg(board, flipped, lichess_marks=marks)
                tracker = BoardTracker(image, flipped)
                self.assertEqual(tracker.board.board_fen(), board.board_fen())
                self.assertEqual(tracker.board.turn, board.turn)
                tracker.observe(image)
                self.assertTrue(tracker.last_position_matches)

    def test_unrecognized_foreground_is_still_rejected(self):
        board = chess.Board('6rk/5p2/8/8/8/8/7R/K7 b - - 0 1')
        image = render_svg(board, lichess_marks=(chess.G7, chess.H2))
        # An unrelated, opaque centered rectangle occupies an empty square.
        image[250:290, 250:290] = (200, 20, 30)
        with self.assertRaises(CalibrationError):
            BoardTracker(image)

    def test_midgame_start_and_next_move_with_both_orientations(self):
        for flipped in (False, True):
            board = chess.Board()
            for move in ('e2e4', 'e7e5', 'g1f3'):
                board.push_uci(move)
            tracker = BoardTracker(render_svg(board, flipped, board.peek()), flipped)
            self.assertEqual(tracker.board.board_fen(), board.board_fen())
            self.assertEqual(tracker.board.turn, chess.BLACK)
            self.assertFalse(tracker.turn_assumed)
            self.assertFalse(tracker.board.castling_rights)
            board.push_uci('b8c6')
            image = render_svg(board, flipped, board.peek())
            self.assertIsNone(tracker.observe(image))
            self.assertEqual(tracker.observe(image).moves, ['b8c6'])

    def test_turn_from_check_or_next_observed_move(self):
        checked = chess.Board('7k/8/8/8/8/8/7R/K7 b - - 0 1')
        self.assertEqual(BoardTracker(render_svg(checked)).board.turn, chess.BLACK)
        board = chess.Board('7k/8/8/8/7p/8/R7/K7 b - - 0 1')
        tracker = BoardTracker(render_svg(board))
        self.assertTrue(tracker.turn_assumed)
        self.assertEqual(tracker.board.turn, chess.WHITE)
        board.push_uci('h4h3')
        tracker.observe(render_svg(board))
        self.assertEqual(tracker.observe(render_svg(board)).moves, ['h4h3'])
        self.assertEqual(tracker.board.fen(), board.fen())
        self.assertFalse(tracker.turn_assumed)

    def test_en_passant_from_highlighted_double_push(self):
        board = chess.Board('7k/3p4/8/4P3/8/8/8/K7 b - - 0 1')
        board.push_uci('d7d5')
        tracker = BoardTracker(render_svg(board, lastmove=board.peek()))
        self.assertEqual(tracker.board.turn, board.turn)
        self.assertTrue(tracker.board.has_legal_en_passant())

    def test_custom_profile_survives_restart(self):
        board = chess.Board()
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'theme.npz'
            BoardTracker(render(board), profile_path=path)
            board.push_uci('e2e4')
            tracker = BoardTracker(render(board, flipped=True), True, turn=chess.BLACK,
                                   castling='KQkq', profile_path=path)
            self.assertEqual(tracker.board.fen(), board.fen())

    def test_replacement_with_same_occupied_squares_is_detected(self):
        board = chess.Board('7k/5np1/8/8/8/8/3BR3/K7 w - - 0 1')
        tracker = BoardTracker(render_svg(board))
        board.set_piece_at(chess.D2, chess.Piece(chess.ROOK, chess.WHITE))
        board.set_piece_at(chess.E2, chess.Piece(chess.BISHOP, chess.WHITE))
        image = render_svg(board)
        for _ in range(5):
            tracker.observe(image)
        self.assertFalse(tracker.last_position_matches)
        self.assertGreaterEqual(tracker.missed, 2)
        self.assertEqual(tracker.resync(image).board_fen(), board.board_fen())
        self.assertTrue(tracker.last_position_matches)

    def test_rejects_invalid_or_unreadable_positions(self):
        board = chess.Board()
        board.remove_piece_at(chess.E1)
        with self.assertRaises(CalibrationError):
            BoardTracker(render_svg(board))

if __name__ == '__main__':
    unittest.main()
