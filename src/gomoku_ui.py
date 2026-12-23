"""Pygame 渲染與事件迴圈。

遊戲流程在 `Gomoku.GameController`，本模組只負責把狀態畫出來、把輸入轉給
控制器。像素與棋盤格的換算只有 `pixel_to_cell` 一份，hover 與點擊共用。
"""
import math
import os

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
# 從其他視窗切回來的第一下點擊照常送出，否則 SDL 只拿它取得焦點
os.environ.setdefault("SDL_MOUSE_FOCUS_CLICKTHROUGH", "1")
import pygame

import theme

FONT_FILE = os.path.join("assets", "fonts", "NotoSansTC-Subset.ttf")
BOLD_FONT_FILE = os.path.join("assets", "fonts", "NotoSansTC-Bold-Subset.ttf")   # 只含「執黑白」
FPS = 30
BOARD_SIDE_H = 5        # 棋盤側邊厚度
ROLE_R = 32             # 選角色的棋子半徑
SUPERSAMPLE = 4         # 棋子先放大畫再縮小，邊緣才平滑

RULES_TEXT = [
    "勝利條件：五子連線",
    "",
    "1. 黑方在棋盤中心落下第 1 手棋。",
    "2. 白方在棋盤中心的 3x3 方格內落下第 2 手棋。",
    "3. 黑方在棋盤中心的 5x5 方格內落下第 3 手棋，確立 26 種連珠開局之一。",
    "4. 白方在棋盤的空點處落下第 4 手。",
    "5. 黑方有三三、四四及長連禁手（包含四三三、三三四...），不能下在禁手點。換言之，黑方唯一獲勝的可能為下出四三。黑方沒有可以下的位置時判為和局。",
    "6. 白方無任何禁點，長連亦為勝。",
    "7. 五連與禁手同時形成則不算禁手，黑方可算獲勝。",
    "",
    "禁點規則說明：",
    "1. 雙活三禁點",
    "2. 雙活四禁點",
    "3. 長連禁點",
    "注意：若其中一個三無法形成連四，僅能成為死四，則禁點不成立。此即為「以禁解禁」原則。",
    "",
    "前三手會框出可以下的範圍。",
    "黑棋回合會以灰色 × 標出禁手點。",
    "詳細資訊請到 https://587.renju.org.tw/teach/teach018.htm",
]

_NO_LINE_START = "，。、）」：；！？"

BUTTON_LABELS = {"restart": "重玩", "undo": "悔棋", "rules": "規則"}
# 兩行標籤：全形括號在字身內偏一側擺放，放進單行會讓文字看起來不置中
ROLE_LABELS = {1: ("執黑", "先手"), 2: ("執白", "後手")}


# ---------- 版面與命中判定（只依賴 layout，可單獨測試）----------

# 像素座標換成最近的棋盤格；落在棋盤外緣半格以外回傳 None
def pixel_to_cell(layout, pos):
    x = math.floor((pos[0] - layout.MARGIN) / layout.GRID + 0.5)
    y = math.floor((pos[1] - layout.MARGIN) / layout.GRID + 0.5)
    if 0 <= x < layout.BOARD_MAX and 0 <= y < layout.BOARD_MAX:
        return x, y
    return None


# 棋盤木框：格線外擴半格多一點，邊緣的棋子才不會超出木框
def board_frame_rect(layout):
    pad = layout.GRID // 2 + 4
    return pygame.Rect(layout.MARGIN - pad, layout.MARGIN - pad, layout.LEN + 2 * pad, layout.LEN + 2 * pad)


# 棋盤上方標題列的中線
def header_center_y(layout):
    return board_frame_rect(layout).top // 2


def cell_center(layout, x, y):
    return layout.MARGIN + x * layout.GRID, layout.MARGIN + y * layout.GRID


# 天元與四個角星
def star_points(layout):
    near, far = 3, layout.BOARD_MAX - 4
    return [(layout.MIDPOINT_X, layout.MIDPOINT_Y)] + [(x, y) for x in (near, far) for y in (near, far)]


# 開局可落子範圍，邊界落在格線之間
def limit_rect(layout, radius):
    cx, cy = cell_center(layout, layout.MIDPOINT_X, layout.MIDPOINT_Y)
    half = radius * layout.GRID + layout.GRID // 2
    return pygame.Rect(cx - half, cy - half, 2 * half, 2 * half)


# 三顆等寬按鈕以視窗中心對齊，置於棋盤下方
def button_rects(layout):
    row_w = 3 * layout.BUTTON_W + 2 * layout.BUTTON_GAP
    left = layout.CENTER_X - row_w // 2
    step = layout.BUTTON_W + layout.BUTTON_GAP
    return {name: pygame.Rect(left + i * step, layout.BUTTON_TOP, layout.BUTTON_W, layout.BUTTON_H)
            for i, name in enumerate(("restart", "undo", "rules"))}


def button_at(layout, pos):
    for name, rect in button_rects(layout).items():
        if rect.collidepoint(pos):
            return name
    return None


# 狀態列中央的黑白計時，左右對稱
def clock_rects(layout):
    w, h, gap = 104, 26, 8
    top = layout.WIN_H - layout.STATUS_H + (layout.STATUS_H - h) // 2
    return {1: pygame.Rect(layout.CENTER_X - gap // 2 - w, top, w, h),
            2: pygame.Rect(layout.CENTER_X + gap // 2, top, w, h)}


# 選角色的兩顆棋子，圓心在天元左右各兩格半
def role_rects(layout):
    rects = {}
    cx, cy = cell_center(layout, layout.MIDPOINT_X, layout.MIDPOINT_Y)
    for player, side in ((1, -1), (2, 1)):
        rects[player] = pygame.Rect(0, 0, 2 * ROLE_R, 2 * ROLE_R)
        rects[player].center = cx + side * layout.GRID * 5 // 2, cy
    return rects


def role_at(layout, pos):
    for player, rect in role_rects(layout).items():
        if math.dist(rect.center, pos) <= ROLE_R:
            return player
    return None


def rules_panel_rect(layout):
    return pygame.Rect(30, 30, layout.WIN_W - 60, layout.WIN_H - 60)


def rules_close_rect(layout):
    panel = rules_panel_rect(layout)
    return pygame.Rect(panel.centerx - 50, panel.bottom - 55, 100, 40)


# 滑鼠左鍵的路由：規則疊加層優先，其次角色選擇、按鈕、棋盤
def dispatch(ctl, renderer, layout, pos):
    if ctl.show_rules:
        if rules_close_rect(layout).collidepoint(pos):
            ctl.toggle_rules()
        return
    button = button_at(layout, pos)
    if button == "rules":
        ctl.toggle_rules()
        renderer.rules_offset = 0
        return
    if button == "restart":
        ctl.restart()
        return
    if button == "undo":
        ctl.undo()
        return
    if ctl.phase == "role":
        player = role_at(layout, pos)
        if player is not None:
            ctl.choose_role(player)
        return
    cell = pixel_to_cell(layout, pos)
    if cell is None:
        ctl.click_off_board()
    else:
        ctl.click(*cell)


# ---------- 繪圖 ----------

def _lerp(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


# AI 一手常不到 0.1 秒，只顯示整秒會一直是 0
def _fmt_clock(seconds):
    cs = int(seconds * 100)
    return f"{cs // 6000:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


# 縮小再放大，得到邊緣柔和的陰影
def _soften(surf, factor):
    w, h = surf.get_size()
    small = pygame.transform.smoothscale(surf, (max(1, w // factor), max(1, h // factor)))
    return pygame.transform.smoothscale(small, (w, h))


class Renderer:
    def __init__(self, layout, base_dir):
        # 只用到畫面與字型，不初始化音效（CI 與部分 Linux 環境沒有音效裝置）
        pygame.display.init()
        pygame.font.init()
        self.layout = layout
        # 8-bit 調色盤 GIF 不能 smoothscale；視窗建立前也不能 convert_alpha，改畫進 32-bit Surface
        gif = pygame.image.load(os.path.join(base_dir, "200w.gif"))
        icon = pygame.Surface(gif.get_size(), pygame.SRCALPHA, 32)
        icon.blit(gif, (0, 0))
        # 部分平台在建立視窗之後才設 icon 不會生效
        pygame.display.set_icon(pygame.transform.smoothscale(icon, (64, 64)))
        self.screen = pygame.display.set_mode((layout.WIN_W, layout.WIN_H))
        pygame.display.set_caption("Gomoku")
        self._font_paths = {False: os.path.join(base_dir, FONT_FILE), True: os.path.join(base_dir, BOLD_FONT_FILE)}
        self._fonts = {}
        self.notice_rect = None
        self.piece_r = layout.GRID // 2 - 1
        self._pieces = {color: self._make_piece(color, self.piece_r) for color in (1, 2)}
        self._piece_shadow = self._make_piece_shadow(self.piece_r)
        self._role_pieces = {color: self._make_piece(color, ROLE_R) for color in (1, 2)}
        self._role_shadow = self._make_piece_shadow(ROLE_R)
        self._board_shadow = self._make_board_shadow()
        self._ghosts = {}
        for color, piece in self._pieces.items():
            self._ghosts[color] = piece.copy()
            self._ghosts[color].set_alpha(theme.GHOST_ALPHA)
        self._move_nums = {}
        self._dim_surf = pygame.Surface(self.screen.get_size(), pygame.SRCALPHA)
        self._dim_surf.fill(theme.OVERLAY_DIM)
        self.rules_offset = 0
        self._rules_lines = self._wrap_rules()
        visible = rules_close_rect(layout).top - 10 - self._rules_text_top()
        line_h = self.font(theme.FONT_RULES).get_linesize()
        self.rules_max_offset = max(0, len(self._rules_lines) * line_h - visible)

    def font(self, size, bold=False):
        key = size, bold
        if key not in self._fonts:
            self._fonts[key] = pygame.font.Font(self._font_paths[bold], size)
        return self._fonts[key]

    # 棋子預先畫成帶漸層與高光的 Surface，每幀直接 blit
    def _make_piece(self, color, radius):
        r = radius * SUPERSAMPLE
        top, bottom = ((theme.BLACK_PIECE_TOP, theme.BLACK_PIECE_BOTTOM) if color == 1
                       else (theme.WHITE_PIECE_TOP, theme.WHITE_PIECE_BOTTOM))
        size = 2 * radius + 3
        surf = pygame.Surface((size * SUPERSAMPLE,) * 2, pygame.SRCALPHA)
        c = size * SUPERSAMPLE // 2
        steps = r
        for i in range(steps):
            t = i / steps
            rr = r - i * r / steps
            off = i * r / (steps * 3)          # 亮部往左上偏
            pygame.draw.circle(surf, _lerp(bottom, top, t), (c - off, c - off), rr)
        pygame.draw.circle(surf, theme.PIECE_OUTLINE, (c, c), r, SUPERSAMPLE // 2)
        return pygame.transform.smoothscale(surf, (size, size))

    def _make_piece_shadow(self, radius):
        size = 2 * radius + 9
        surf = pygame.Surface((size, size), pygame.SRCALPHA)
        surf.fill((*theme.SHADOW, 0))
        pygame.draw.circle(surf, (*theme.SHADOW, 130), (size // 2, size // 2), radius)
        return _soften(surf, 3)

    def _make_board_shadow(self):
        frame = board_frame_rect(self.layout)
        pad = 24
        surf = pygame.Surface((frame.width + 2 * pad, frame.height + 2 * pad), pygame.SRCALPHA)
        surf.fill((*theme.SHADOW, 0))
        pygame.draw.rect(surf, (*theme.SHADOW, 80), surf.get_rect().inflate(-2 * pad, -2 * pad), border_radius=6)
        return _soften(surf, 12)

    def _rules_text_top(self):
        return rules_panel_rect(self.layout).top + 60

    # 逐字換行；句讀不放行首，改掛在上一行尾，因此換行寬度預留一個字
    def _wrap_rules(self):
        font = self.font(theme.FONT_RULES)
        width = rules_panel_rect(self.layout).width - 40 - theme.FONT_RULES
        lines = []
        for para in RULES_TEXT:
            line = ""
            for ch in para:
                if font.size(line + ch)[0] > width and ch not in _NO_LINE_START:
                    lines.append(line)
                    line = ch
                else:
                    line += ch
            lines.append(line)
        return lines

    def scroll_rules(self, dy):
        self.rules_offset = min(max(0, self.rules_offset + dy), self.rules_max_offset)

    def hover_cell(self, ctl, pos):
        cell = pixel_to_cell(self.layout, pos)
        return cell if cell is not None and ctl.can_place(*cell) else None

    def _text(self, text, size, color, center=None, topleft=None, midleft=None, midright=None, bold=False):
        surf = self.font(size, bold).render(text, True, color)
        rect = surf.get_rect()
        if center:
            rect.center = center
        elif topleft:
            rect.topleft = topleft
        elif midleft:
            rect.midleft = midleft
        elif midright:
            rect.midright = midright
        self.screen.blit(surf, rect)
        return rect

    def draw_frame(self, ctl, mouse_pos):
        L = self.layout
        self.screen.fill(theme.WINDOW_BG)
        self._draw_board()
        self._draw_limit(ctl.limit_radius)
        self._draw_stones(ctl)
        self._draw_marks(ctl, mouse_pos)
        self.notice_rect = self._text(ctl.notice, theme.FONT_NOTICE, theme.TEXT_PRIMARY,
                                      center=(L.CENTER_X, header_center_y(L)))
        self._draw_buttons(ctl, mouse_pos)
        self._draw_status(ctl)
        if ctl.phase == "role" and not ctl.show_rules:
            self._draw_role_select(mouse_pos)
        if ctl.show_rules:
            self._draw_rules(mouse_pos)

    def _draw_board(self):
        L = self.layout
        frame = board_frame_rect(L)
        self.screen.blit(self._board_shadow, self._board_shadow.get_rect(center=(frame.centerx, frame.centery + 10)))
        pygame.draw.rect(self.screen, theme.BOARD_SIDE, frame.move(0, BOARD_SIDE_H), border_radius=6)
        pygame.draw.rect(self.screen, theme.BOARD_BG, frame, border_radius=6)
        for i in range(L.NUM):
            p = L.MARGIN + i * L.GRID
            pygame.draw.line(self.screen, theme.GRID_LINE, (L.MARGIN, p), (L.MARGIN + L.LEN, p))
            pygame.draw.line(self.screen, theme.GRID_LINE, (p, L.MARGIN), (p, L.MARGIN + L.LEN))
        for x, y in star_points(L):
            pygame.draw.circle(self.screen, theme.STAR_POINT, cell_center(L, x, y), 4)

    # 開局限制：框出可以下的範圍，範圍外淡化
    def _draw_limit(self, radius):
        if radius is None:
            return
        frame = board_frame_rect(self.layout)
        box = limit_rect(self.layout, radius)
        shade = pygame.Surface(frame.size, pygame.SRCALPHA)
        pygame.draw.rect(shade, theme.LIMIT_SHADE, shade.get_rect(), border_radius=6)
        shade.fill((0, 0, 0, 0), box.move(-frame.left, -frame.top))
        self.screen.blit(shade, frame)
        pygame.draw.rect(self.screen, theme.LIMIT_FRAME, box, 2)

    def _move_num(self, n, color):
        key = n, color
        if key not in self._move_nums:
            fg = theme.TEXT_ON_DARK if color == 1 else theme.TEXT_PRIMARY
            self._move_nums[key] = self.font(theme.FONT_MOVE_NUM).render(str(n), True, fg)
        return self._move_nums[key]

    def _draw_stones(self, ctl):
        for n, (x, y, color) in enumerate(ctl.state.moves, start=1):
            cx, cy = cell_center(self.layout, x, y)
            piece = self._pieces[color]
            self.screen.blit(self._piece_shadow, self._piece_shadow.get_rect(center=(cx, cy + 2)))
            self.screen.blit(piece, piece.get_rect(center=(cx, cy)))
            num = self._move_num(n, color)
            self.screen.blit(num, num.get_rect(center=(cx, cy)))

    def _draw_marks(self, ctl, mouse_pos):
        L = self.layout
        for x, y in ctl.forbidden:
            cx, cy = cell_center(L, x, y)
            d = L.GRID // 5
            pygame.draw.line(self.screen, theme.FORBIDDEN_MARK, (cx - d, cy - d), (cx + d, cy + d), 2)
            pygame.draw.line(self.screen, theme.FORBIDDEN_MARK, (cx - d, cy + d), (cx + d, cy - d), 2)
        if ctl.state.moves:
            x, y, _ = ctl.state.moves[-1]
            cx, cy = cell_center(L, x, y)
            pygame.draw.rect(self.screen, theme.LAST_MOVE_MARK,
                             (cx - self.piece_r - 1, cy - self.piece_r - 1, 2 * self.piece_r + 3, 2 * self.piece_r + 3), 1)
        cell = self.hover_cell(ctl, mouse_pos)
        if cell is not None:
            ghost = self._ghosts[ctl.player]
            self.screen.blit(ghost, ghost.get_rect(center=cell_center(L, *cell)))
        if ctl.win_line:
            ends = sorted(ctl.win_line)
            start, end = cell_center(L, *ends[0]), cell_center(L, *ends[-1])
            for color, width in ((theme.WIN_LINE_CASING, 7), (theme.WIN_LINE, 3)):
                pygame.draw.line(self.screen, color, start, end, width)
                for point in (start, end):
                    pygame.draw.circle(self.screen, color, point, width // 2)

    def _draw_button(self, rect, label, enabled, hovered):
        if enabled:
            bg = theme.BUTTON_BG_HOVER if hovered else theme.BUTTON_BG
            pygame.draw.rect(self.screen, bg, rect, border_radius=8)
        pygame.draw.rect(self.screen, theme.BUTTON_BORDER, rect, 1, border_radius=8)
        color = theme.TEXT_PRIMARY if enabled else theme.BUTTON_DISABLED_TEXT
        self._text(label, theme.FONT_BUTTON, color, center=rect.center)

    def _draw_buttons(self, ctl, mouse_pos):
        enabled = {"restart": ctl.can_restart, "undo": ctl.can_undo, "rules": True}
        for name, rect in button_rects(self.layout).items():
            self._draw_button(rect, BUTTON_LABELS[name], enabled[name], rect.collidepoint(mouse_pos))

    def _draw_status(self, ctl):
        L = self.layout
        bar = pygame.Rect(0, L.WIN_H - L.STATUS_H, L.WIN_W, L.STATUS_H)
        pygame.draw.rect(self.screen, theme.STATUS_BG, bar)
        size, color = theme.FONT_STATUS, theme.TEXT_PRIMARY
        self._text(f"第 {ctl.roundCounter} 手", size, color, midleft=(12, bar.centery))
        running = ctl.phase in ("player", "ai")
        for player, rect in clock_rects(L).items():
            active = running and ctl.state.current_player == player
            if active:
                pygame.draw.rect(self.screen, theme.ACTIVE_BG, rect, border_radius=8)
            self._text(f"{'黑' if player == 1 else '白'} {_fmt_clock(ctl.colour_total(player))}", size,
                       theme.TEXT_ON_DARK if active else color, center=rect.center)
        if ctl.phase == "ai":
            right = f"AI 思考中 {ctl.turn_elapsed():.1f}s"
        elif ctl.phase == "player":
            right = f"本手 {ctl.turn_elapsed():.0f}s"
        elif ctl.last_ai_time is not None:
            right = f"AI 耗時 {ctl.last_ai_time:.2f}s"
        else:
            right = ""
        self._text(right, size, color, midright=(L.WIN_W - 12, bar.centery))

    def _dim(self):
        self.screen.blit(self._dim_surf, (0, 0))

    # 兩顆放大的棋子直接放在棋盤上，懸停時微微浮起
    def _draw_role_select(self, mouse_pos):
        hovered = role_at(self.layout, mouse_pos)
        for player, rect in role_rects(self.layout).items():
            cx, cy = rect.center
            self.screen.blit(self._role_shadow, self._role_shadow.get_rect(center=(cx, cy + 4)))
            if player == hovered:
                cy -= 3
            piece = self._role_pieces[player]
            self.screen.blit(piece, piece.get_rect(center=(cx, cy)))
            fg = theme.TEXT_ON_DARK if player == 1 else theme.TEXT_PRIMARY
            main, sub = ROLE_LABELS[player]
            self._text(main, theme.FONT_ROLE, fg, center=(cx, cy - 7), bold=True)
            self._text(sub, theme.FONT_ROLE_SUB, fg, center=(cx, cy + 10))

    def _draw_rules(self, mouse_pos):
        self._dim()
        panel = rules_panel_rect(self.layout)
        pygame.draw.rect(self.screen, theme.PANEL_BG, panel, border_radius=10)
        self._text("遊戲規則", theme.FONT_NOTICE, theme.TEXT_PRIMARY, center=(panel.centerx, panel.top + 30))
        close = rules_close_rect(self.layout)
        top = self._rules_text_top()
        area = pygame.Rect(panel.left + 20, top, panel.width - 40, close.top - 10 - top)
        font = self.font(theme.FONT_RULES)
        line_h = font.get_linesize()
        self.screen.set_clip(area)
        for i, line in enumerate(self._rules_lines):
            y = top + i * line_h - self.rules_offset
            if area.top - line_h < y < area.bottom:
                self.screen.blit(font.render(line, True, theme.TEXT_PRIMARY), (area.left, y))
        self.screen.set_clip(None)
        self._draw_button(close, "關閉", True, close.collidepoint(mouse_pos))


# ---------- 事件迴圈 ----------

def run(controller_cls, engine, layout, base_dir):
    renderer = Renderer(layout, base_dir)
    ai_done = pygame.event.custom_type()

    # 背景執行緒只 post 事件，狀態由主執行緒在收到事件時套用
    # AI 思考中關掉視窗時，搜索結束才 post，那時 pygame 已經 quit
    def post(x, y):
        try:
            pygame.event.post(pygame.event.Event(ai_done, x=x, y=y))
        except pygame.error:
            pass

    ctl = controller_cls(engine, post=post)
    clock = pygame.time.Clock()
    running = True
    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                dispatch(ctl, renderer, layout, event.pos)
            elif event.type == pygame.MOUSEWHEEL and ctl.show_rules:
                renderer.scroll_rules(-event.y * 30)
            elif event.type == ai_done:
                ctl.apply_ai_move(event.x, event.y)
        renderer.draw_frame(ctl, pygame.mouse.get_pos())
        pygame.display.flip()
        clock.tick(FPS)
    pygame.quit()
    return ctl
