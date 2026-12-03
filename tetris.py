#!/usr/bin/env python3
"""Tetris — Python + Pygame single-file implementation.

The board is 10 columns x 26 rows (taller than the classic 20 rows), so the
game is harder to end by reaching the top.

Controls:
    Left/Right arrows   move
    Up arrow            rotate
    Down arrow          soft drop
    Space               hard drop
    P                   pause / resume
    R                   restart
    M                   mute / unmute
    Enter               start (menu) / back to menu (game over)
    Esc                 quit
"""

import json
import math
import os
import random
import sys
from array import array

try:
    import pygame
except ImportError:
    raise SystemExit("pygame is missing. Install it with: pip install pygame")


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

COLS, ROWS = 10, 26
CELL_MIN, CELL_MAX = 20, 34

ANNOUNCE_TEXTS = {
    1: "FIRST BLOOD!",
    2: "DOUBLE KILL!",
    3: "TRIPLE KILL!",
    4: "PENTAKILL!",
}
ANNOUNCE_TIME = 1400  # milliseconds

BG = (18, 18, 26)
PANEL_BG = (26, 26, 36)
GRID_LINE = (42, 42, 58)
TEXT = (230, 230, 235)
TEXT_DIM = (140, 140, 155)
ACCENT = (255, 215, 90)
MUTED_COLOR = (255, 80, 80)

COLORS = {
    "I": (0, 240, 240),
    "O": (240, 240, 0),
    "T": (160, 0, 240),
    "S": (0, 240, 0),
    "Z": (240, 0, 0),
    "J": (0, 0, 240),
    "L": (240, 160, 0),
}

SHAPES = {
    "I": [[0, 0, 0, 0], [1, 1, 1, 1], [0, 0, 0, 0], [0, 0, 0, 0]],
    "O": [[1, 1], [1, 1]],
    "T": [[0, 1, 0], [1, 1, 1], [0, 0, 0]],
    "S": [[0, 1, 1], [1, 1, 0], [0, 0, 0]],
    "Z": [[1, 1, 0], [0, 1, 1], [0, 0, 0]],
    "J": [[1, 0, 0], [1, 1, 1], [0, 0, 0]],
    "L": [[0, 0, 1], [1, 1, 1], [0, 0, 0]],
}

DIFFICULTIES = [("EASY", 1), ("NORMAL", 5), ("HARD", 9)]
SCORE_TABLE = {1: 100, 2: 300, 3: 500, 4: 800}
LINES_PER_LEVEL = 10
ROTATION_KICKS = (0, -1, 1, -2, 2)


def rotate_matrix(matrix):
    """Rotate a matrix 90 degrees clockwise."""
    return [list(row) for row in zip(*matrix[::-1])]


def fall_interval(level):
    """Milliseconds per row drop at a given level."""
    return max(60, 1000 - (level - 1) * 80)


def points_for(n_lines, level):
    """Score for clearing n_lines at a given level."""
    return SCORE_TABLE.get(n_lines, 0) * level


def level_for(start_level, lines):
    """Current level after clearing `lines` rows from a starting level."""
    return min(20, start_level + lines // LINES_PER_LEVEL)


def highscore_path():
    """Save next to the script, or in App Support when running from the .app."""
    script = os.path.abspath(__file__)
    if ".app/Contents/Resources" in script:
        base = os.path.join(
            os.path.expanduser("~"), "Library", "Application Support", "Tetris"
        )
        try:
            os.makedirs(base, exist_ok=True)
        except OSError:
            pass
        return os.path.join(base, "highscore.json")
    return os.path.join(os.path.dirname(script), "highscore.json")


def load_highscore(path=None):
    path = path or highscore_path()
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return int(json.load(fh).get("score", 0))
    except (OSError, ValueError):
        return 0


def save_highscore(score, path=None):
    path = path or highscore_path()
    try:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"score": int(score)}, fh)
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Pure game logic (no pygame dependency)
# ---------------------------------------------------------------------------


class Tetromino:
    """A falling piece: shape kind plus its board position."""

    def __init__(self, kind):
        self.kind = kind
        self.matrix = [row[:] for row in SHAPES[kind]]
        self.x = (COLS - len(self.matrix[0])) // 2
        self.y = 0

    def cells(self):
        """Yield (x, y) board coordinates occupied by the piece."""
        for r, row in enumerate(self.matrix):
            for c, val in enumerate(row):
                if val:
                    yield self.x + c, self.y + r


class Board:
    """The playfield grid. Row 0 is the top, ROWS-1 is the bottom."""

    def __init__(self):
        self.grid = [[0] * COLS for _ in range(ROWS)]

    def fits(self, piece, dx=0, dy=0, matrix=None):
        """True if the piece (optionally shifted/rotated) is inside the board."""
        m = matrix if matrix is not None else piece.matrix
        for r, row in enumerate(m):
            for c, val in enumerate(row):
                if not val:
                    continue
                x, y = piece.x + c + dx, piece.y + r + dy
                if x < 0 or x >= COLS or y >= ROWS:
                    return False
                if y >= 0 and self.grid[y][x]:
                    return False
        return True

    def lock(self, piece):
        for x, y in piece.cells():
            if 0 <= y < ROWS:
                self.grid[y][x] = piece.kind

    def clear_lines(self):
        """Remove full rows; return how many were cleared."""
        remaining = [row for row in self.grid if any(v == 0 for v in row)]
        cleared = ROWS - len(remaining)
        if cleared:
            self.grid = [[0] * COLS for _ in range(cleared)] + remaining
        return cleared


# ---------------------------------------------------------------------------
# Pygame game
# ---------------------------------------------------------------------------


class Game:
    def __init__(self):
        self.mixer_ok = False
        try:
            pygame.mixer.pre_init(44100, -16, 1, 512)
        except pygame.error:
            pass
        try:
            pygame.init()
        except pygame.error:
            pass
        try:
            pygame.mixer.init()
            self.mixer_ok = pygame.mixer.get_init() is not None
        except pygame.error:
            self.mixer_ok = False

        # Adaptive cell size so the window fits the screen.
        try:
            desktop_w, desktop_h = pygame.display.get_desktop_sizes()[0]
        except (pygame.error, IndexError):
            desktop_w, desktop_h = 1280, 800
        cell = min(
            (desktop_h - 100) // ROWS,
            (desktop_w - 260) // (COLS + 7),
        )
        self.cell = max(CELL_MIN, min(CELL_MAX, cell))
        self.margin = 18
        self.gap = 24
        self.panel_w = max(190, self.cell * 7)

        board_w = COLS * self.cell
        board_h = ROWS * self.cell
        win_w = self.margin * 2 + board_w + self.gap + self.panel_w
        win_h = self.margin * 2 + board_h
        try:
            self.screen = pygame.display.set_mode((win_w, win_h))
        except pygame.error as exc:
            print("Tetris: could not open the game window:", exc, file=sys.stderr)
            pygame.quit()
            raise SystemExit(1)
        pygame.display.set_caption("Tetris")

        self.clock = pygame.time.Clock()
        self._make_fonts()
        self._make_sounds()

        self.high_score = load_highscore()
        self.state = "menu"
        self.menu_index = 0
        self.score = 0
        self.lines = 0
        self.level = 1
        self.start_level = 1
        self.muted = False
        self.announce = None
        self.board = Board()
        self.bag = []
        self.current = None
        self.next_piece = None
        self.fall_timer = 0.0
        self.hold_left = 200
        self.hold_right = 200
        self.hold_down = 80

    # -- setup helpers ------------------------------------------------------

    def _make_fonts(self):
        c = self.cell
        self.font_title = pygame.font.Font(None, c * 3)
        self.font_big = pygame.font.Font(None, c * 2)
        self.font_announce = pygame.font.Font(None, max(24, min(64, c * 2)))
        self.font_stat = pygame.font.Font(None, max(16, c * 3 // 5))
        self.font_small = pygame.font.Font(None, max(13, c * 5 // 12))

    def _note(self, freq, ms, volume=1.0, vibrato=0.0):
        """A rich single note: fundamental + harmonics with soft decay."""
        rate = 44100
        n = int(rate * ms / 1000)
        buf = array("h")
        for i in range(n):
            t = i / rate
            f = freq * (1.0 + vibrato * math.sin(2 * math.pi * 5.5 * t))
            w = math.sin(2 * math.pi * f * t)
            w += 0.45 * math.sin(2 * math.pi * 2 * f * t)
            w += 0.2 * math.sin(2 * math.pi * 3 * f * t)
            w *= 0.6  # normalize summed harmonics
            env = min(1.0, i / (0.008 * rate)) * math.exp(-3.0 * i / n)
            buf.append(int(volume * 32767 * w * env))
        return buf

    def _noise(self, ms, volume=1.0):
        """A short decaying noise burst for punchy impacts."""
        rate = 44100
        n = int(rate * ms / 1000)
        buf = array("h")
        for i in range(n):
            env = math.exp(-6.0 * i / n)
            buf.append(int(volume * 32767 * random.uniform(-1, 1) * env))
        return buf

    def _phrase(self, notes, volume=0.5, impact=0.0, vibrato=0.0):
        """Concatenate notes [(freq, ms, gap_ms)] with an optional impact burst."""
        rate = 44100
        buf = array("h")
        if impact > 0:
            buf.extend(self._noise(int(0.06 * rate), impact))
        for freq, ms, gap in notes:
            buf.extend(self._note(freq, ms, volume, vibrato=vibrato))
            if gap > 0:
                buf.extend(array("h", [0]) * int(rate * gap / 1000))
        return pygame.mixer.Sound(buffer=buf)

    def _tone(self, freq, ms, volume=0.25):
        return self._phrase([(freq, ms, 0)], volume=volume)

    def _make_sounds(self):
        self.sounds = {}
        if not self.mixer_ok:
            return
        try:
            self.sounds["rotate"] = self._tone(320, 40)
            self.sounds["clear"] = [
                # 1 line: punchy "FIRST BLOOD" sting
                self._phrase([(660, 70, 10), (990, 200, 0)], volume=0.5, impact=0.2),
                # 2 lines: rising DOUBLE KILL
                self._phrase(
                    [(523, 90, 10), (659, 90, 10), (784, 240, 0)],
                    volume=0.55,
                    impact=0.3,
                ),
                # 3 lines: TRIPLE KILL fanfare
                self._phrase(
                    [
                        (392, 90, 10),
                        (523, 90, 10),
                        (659, 90, 10),
                        (784, 90, 10),
                        (1046, 280, 0),
                    ],
                    volume=0.6,
                    impact=0.4,
                ),
                # 4 lines: epic PENTAKILL arpeggio
                self._phrase(
                    [
                        (392, 100, 8),
                        (523, 100, 8),
                        (659, 100, 8),
                        (784, 100, 8),
                        (1046, 100, 8),
                        (1318, 360, 0),
                    ],
                    volume=0.65,
                    impact=0.5,
                    vibrato=0.01,
                ),
            ]
            self.sounds["levelup"] = self._phrase(
                [(523, 100, 10), (784, 180, 0)], volume=0.5
            )
            self.sounds["gameover"] = self._phrase(
                [(440, 160, 10), (330, 160, 10), (220, 380, 0)], volume=0.45
            )
        except pygame.error:
            self.sounds = {}
            self.mixer_ok = False

    def play_sound(self, name, n=0):
        if self.muted or not self.mixer_ok:
            return
        sound = self.sounds.get(name)
        if sound is None:
            return
        if isinstance(sound, list):
            sound = sound[min(n, len(sound) - 1)]
        sound.play()

    # -- gameplay -----------------------------------------------------------

    def _draw_piece_from_bag(self):
        if not self.bag:
            self.bag = list(SHAPES)
            random.shuffle(self.bag)
        return self.bag.pop()

    def _spawn(self):
        self.current = (
            self.next_piece
            if self.next_piece is not None
            else Tetromino(self._draw_piece_from_bag())
        )
        self.next_piece = Tetromino(self._draw_piece_from_bag())
        if not self.board.fits(self.current):
            self.state = "gameover"
            self.play_sound("gameover")
            self._update_high_score()
            save_highscore(self.high_score)

    def _update_high_score(self):
        if self.score > self.high_score:
            self.high_score = self.score

    def start_game(self):
        if self.score > self.high_score:
            save_highscore(self.high_score)
        name, level = DIFFICULTIES[self.menu_index]
        self.start_level = level
        self.score = 0
        self.lines = 0
        self.level = level
        self.board = Board()
        self.bag = []
        self.current = None
        self.next_piece = None
        self.fall_timer = 0.0
        self._spawn()
        self.state = "playing"

    def move(self, dx):
        if self.board.fits(self.current, dx=dx):
            self.current.x += dx

    def rotate(self):
        m = rotate_matrix(self.current.matrix)
        for kick in ROTATION_KICKS:
            if self.board.fits(self.current, dx=kick, matrix=m):
                self.current.matrix = m
                self.current.x += kick
                self.play_sound("rotate")
                return

    def soft_drop(self):
        if self.board.fits(self.current, dy=1):
            self.current.y += 1
            self.score += 1
            self._update_high_score()
            return True
        self._lock()
        return False

    def hard_drop(self):
        while self.board.fits(self.current, dy=1):
            self.current.y += 1
            self.score += 2
        self._update_high_score()
        self._lock()

    def _lock(self):
        self.board.lock(self.current)
        cleared = self.board.clear_lines()
        if cleared:
            self.score += points_for(cleared, self.level)
            self.lines += cleared
            self.announce = [ANNOUNCE_TEXTS.get(cleared, ""), ANNOUNCE_TIME]
            new_level = level_for(self.start_level, self.lines)
            if new_level > self.level:
                self.level = new_level
                self.play_sound("levelup")
            else:
                self.play_sound("clear", cleared - 1)
            self._update_high_score()
        self.fall_timer = 0.0
        self._spawn()

    def update(self, dt):
        if self.state != "playing":
            return
        if self.announce:
            self.announce[1] -= dt
            if self.announce[1] <= 0:
                self.announce = None
        interval = fall_interval(self.level)
        self.fall_timer += dt
        while self.fall_timer >= interval:
            self.fall_timer -= interval
            if not self.soft_drop():
                break

        # Held-key auto-repeat for movement.
        keys = pygame.key.get_pressed()
        if keys[pygame.K_LEFT]:
            self.hold_left -= dt
            if self.hold_left <= 0:
                self.move(-1)
                self.hold_left = 50
        else:
            self.hold_left = 200
        if keys[pygame.K_RIGHT]:
            self.hold_right -= dt
            if self.hold_right <= 0:
                self.move(1)
                self.hold_right = 50
        else:
            self.hold_right = 200
        if keys[pygame.K_DOWN]:
            self.hold_down -= dt
            if self.hold_down <= 0:
                self.soft_drop()
                self.hold_down = 50
        else:
            self.hold_down = 80

    # -- input --------------------------------------------------------------

    def handle_event(self, event):
        if event.type == pygame.QUIT:
            return False
        if event.type == pygame.KEYDOWN:
            return self._handle_key(event.key)
        if event.type == pygame.MOUSEBUTTONDOWN and self.state == "menu":
            if event.button == 1:
                self._handle_menu_click(event.pos)
        return True

    def _handle_key(self, key):
        if key == pygame.K_ESCAPE:
            save_highscore(self.high_score)
            return False
        if key == pygame.K_m:
            self.muted = not self.muted
            return True

        if self.state == "menu":
            if key == pygame.K_UP or key == pygame.K_DOWN:
                direction = 1 if key == pygame.K_DOWN else -1
                self.menu_index = (self.menu_index + direction) % len(DIFFICULTIES)
            elif key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                self.start_game()
            return True

        if self.state == "playing":
            if key == pygame.K_LEFT:
                self.move(-1)
                self.hold_left = 200
            elif key == pygame.K_RIGHT:
                self.move(1)
                self.hold_right = 200
            elif key == pygame.K_UP:
                self.rotate()
            elif key == pygame.K_DOWN:
                self.soft_drop()
                self.hold_down = 80
            elif key == pygame.K_SPACE:
                self.hard_drop()
            elif key == pygame.K_p:
                self.state = "paused"
            elif key == pygame.K_r:
                self.start_game()
            return True

        if self.state == "paused":
            if key == pygame.K_p:
                self.state = "playing"
            elif key == pygame.K_r:
                self.start_game()
            return True

        if self.state == "gameover":
            if key == pygame.K_r:
                self.start_game()
            elif key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self.state = "menu"
            return True
        return True

    def _menu_rects(self):
        c = self.cell
        cx = self.screen.get_width() // 2
        base = self.screen.get_height() // 2 - 30
        rects = []
        for i, (name, _) in enumerate(DIFFICULTIES):
            rect = pygame.Rect(0, base + i * (c + 12), 260, c)
            rect.centerx = cx
            rects.append(rect)
        return rects

    def _handle_menu_click(self, pos):
        for i, rect in enumerate(self._menu_rects()):
            if rect.collidepoint(pos):
                self.menu_index = i
                self.start_game()
                return

    # -- rendering ----------------------------------------------------------

    def draw(self):
        self.screen.fill(BG)
        if self.state == "menu":
            self._draw_menu()
        else:
            self._draw_board()
            self._draw_panel()
            if self.state == "paused":
                self._draw_overlay("PAUSED", "P: resume   R: restart   Esc: quit")
            elif self.state == "gameover":
                self._draw_overlay(
                    "GAME OVER",
                    "Score {}   |   R: retry   Enter: menu   Esc: quit".format(self.score),
                )
        if self.announce:
            self._draw_announce()
        pygame.display.flip()

    def _draw_announce(self):
        text = self.announce[0]
        shadow = self.font_announce.render(text, True, (0, 0, 0))
        img = self.font_announce.render(text, True, ACCENT)
        cx = self.margin + COLS * self.cell // 2
        cy = self.margin + ROWS * self.cell // 3
        self.screen.blit(shadow, shadow.get_rect(center=(cx + 3, cy + 3)))
        self.screen.blit(img, img.get_rect(center=(cx, cy)))

    def _draw_block(self, x, y, color, size=None):
        c = size or self.cell
        pygame.draw.rect(self.screen, color, (x, y, c, c))
        light = tuple(min(255, v + 70) for v in color)
        dark = tuple(max(0, v - 70) for v in color)
        pygame.draw.rect(self.screen, light, (x, y, c, 3))
        pygame.draw.rect(self.screen, light, (x, y, 3, c))
        pygame.draw.rect(self.screen, dark, (x, y + c - 3, c, 3))
        pygame.draw.rect(self.screen, dark, (x + c - 3, y, 3, c))

    def _draw_board(self):
        c = self.cell
        x0, y0 = self.margin, self.margin
        board_w, board_h = COLS * c, ROWS * c
        pygame.draw.rect(self.screen, PANEL_BG, (x0, y0, board_w, board_h))
        for r in range(ROWS):
            for col in range(COLS):
                value = self.board.grid[r][col]
                if value:
                    self._draw_block(x0 + col * c, y0 + r * c, COLORS[value])
                else:
                    pygame.draw.rect(
                        self.screen, BG, (x0 + col * c + 1, y0 + r * c + 1, c - 2, c - 2)
                    )
        if self.current and self.state in ("playing", "paused"):
            for x, y in self.current.cells():
                if y >= 0:
                    self._draw_block(x0 + x * c, y0 + y * c, COLORS[self.current.kind])
        pygame.draw.rect(self.screen, GRID_LINE, (x0, y0, board_w, board_h), 2)

    def _draw_panel(self):
        c = self.cell
        x0 = self.margin + COLS * c + self.gap
        y0 = self.margin
        panel_h = ROWS * c
        pygame.draw.rect(self.screen, PANEL_BG, (x0, y0, self.panel_w, panel_h))
        tx = x0 + c // 2

        stats = [
            ("SCORE", str(self.score), TEXT),
            ("HIGH SCORE", str(self.high_score), ACCENT),
            ("LEVEL", str(self.level), TEXT),
            ("LINES", str(self.lines), TEXT),
        ]
        y = y0 + c // 2
        for label, value, color in stats:
            img = self.font_stat.render(label, True, TEXT_DIM)
            self.screen.blit(img, (tx, y))
            img = self.font_big.render(value, True, color)
            self.screen.blit(img, (tx, y + img.get_height() - 4))
            y += c * 2

        img = self.font_stat.render("NEXT", True, TEXT_DIM)
        self.screen.blit(img, (tx, y))
        y += img.get_height() + 6
        box = pygame.Rect(tx, y, c * 4, c * 4)
        pygame.draw.rect(self.screen, BG, box)
        pygame.draw.rect(self.screen, GRID_LINE, box, 2)
        if self.next_piece:
            m = self.next_piece.matrix
            rows, cols = len(m), len(m[0])
            px = box.x + (box.w - cols * c) // 2
            py = box.y + (box.h - rows * c) // 2
            for r, row in enumerate(m):
                for col, val in enumerate(row):
                    if val:
                        self._draw_block(px + col * c, py + r * c, COLORS[self.next_piece.kind])

        if self.muted:
            img = self.font_small.render("MUTED", True, MUTED_COLOR)
            self.screen.blit(img, (tx, y0 + panel_h - img.get_height() - 8))

    def _draw_menu(self):
        c = self.cell
        w, h = self.screen.get_size()
        title = self.font_title.render("TETRIS", True, TEXT)
        self.screen.blit(title, title.get_rect(center=(w // 2, h // 4)))
        sub = self.font_stat.render(
            "Arrow keys to choose, Enter to start", True, TEXT_DIM
        )
        self.screen.blit(sub, sub.get_rect(center=(w // 2, h // 4 + c * 2)))

        for i, (name, lvl) in enumerate(DIFFICULTIES):
            rect = self._menu_rects()[i]
            if i == self.menu_index:
                pygame.draw.rect(self.screen, (60, 60, 90), rect)
                pygame.draw.rect(self.screen, TEXT, rect, 2)
            else:
                pygame.draw.rect(self.screen, PANEL_BG, rect)
                pygame.draw.rect(self.screen, GRID_LINE, rect, 2)
            label = "{}   (level {})".format(name, lvl)
            img = self.font_big.render(label, True, TEXT)
            self.screen.blit(img, img.get_rect(center=rect.center))

        hint = self.font_small.render("M: sound   Esc: quit", True, TEXT_DIM)
        self.screen.blit(hint, hint.get_rect(center=(w // 2, h - c)))

    def _draw_overlay(self, headline, sub):
        w, h = self.screen.get_size()
        veil = pygame.Surface((w, h), pygame.SRCALPHA)
        veil.fill((0, 0, 0, 170))
        self.screen.blit(veil, (0, 0))
        img = self.font_title.render(headline, True, TEXT)
        self.screen.blit(img, img.get_rect(center=(w // 2, h // 2 - self.cell)))
        img = self.font_stat.render(sub, True, TEXT)
        self.screen.blit(img, img.get_rect(center=(w // 2, h // 2 + self.cell)))

    # -- main loop ----------------------------------------------------------

    def run(self):
        running = True
        while running:
            dt = self.clock.tick(60)
            for event in pygame.event.get():
                if not self.handle_event(event):
                    running = False
            self.update(dt)
            self.draw()
        save_highscore(self.high_score)
        pygame.quit()


def main():
    if "--smoke-test" in sys.argv:
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
        game = Game()
        game.start_game()
        for _ in range(5):
            game.update(16)
            game.draw()
        pygame.quit()
        return
    Game().run()


if __name__ == "__main__":
    main()
