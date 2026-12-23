// 盤面與輪次狀態，行為照抄 src/game_state.py
// 不變量：roundCounter === moves.length + 1；輪到誰下由 roundCounter 推導，不另存

export const EMPTY = 0
export const BLACK = 1
export const WHITE = 2

export type Board = readonly (readonly number[])[]   // board[y][x]
export type Point = readonly [x: number, y: number]
export type Move = readonly [x: number, y: number, player: number]
export type ForbiddenChecker = (board: Board, x: number, y: number, player: number) => boolean

export class GameState {
  readonly boardMax: number
  readonly midpoint: number
  board: number[][] = []
  moves: Move[] = []
  roundCounter = 1
  private forbiddenChecker: ForbiddenChecker | null

  constructor(boardMax: number, forbiddenChecker: ForbiddenChecker | null = null) {
    this.boardMax = boardMax
    this.midpoint = Math.floor(boardMax / 2)
    this.forbiddenChecker = forbiddenChecker
    this.reset()
  }

  setForbiddenChecker(checker: ForbiddenChecker | null): void {
    this.forbiddenChecker = checker
  }

  reset(): void {
    this.board = Array.from({ length: this.boardMax }, () => new Array<number>(this.boardMax).fill(EMPTY))
    this.moves = []
    this.roundCounter = 1
  }

  // 黑棋在奇數手、白棋在偶數手
  get currentPlayer(): number {
    return this.roundCounter % 2 === 1 ? BLACK : WHITE
  }

  stoneCount(): number {
    return this.moves.length
  }

  inBounds(x: number, y: number): boolean {
    return x >= 0 && x < this.boardMax && y >= 0 && y < this.boardMax
  }

  isEmpty(x: number, y: number): boolean {
    return this.board[y][x] === EMPTY
  }

  // 第 1 手天元、第 2 手中心 3x3、第 3 手中心 5x5；null 表示不受限
  openingBoxRadius(): number | null {
    return ({ 1: 0, 2: 1, 3: 2 } as Record<number, number>)[this.roundCounter] ?? null
  }

  violatesOpeningRule(x: number, y: number): boolean {
    const radius = this.openingBoxRadius()
    if (radius === null) return false
    return Math.abs(x - this.midpoint) > radius || Math.abs(y - this.midpoint) > radius
  }

  // 範圍必須最先檢查：禁手檢查會把座標交給 C 端存取 board[y][x]
  isValidMove(x: number, y: number, player: number = this.currentPlayer): boolean {
    if (!this.inBounds(x, y)) return false
    if (!this.isEmpty(x, y)) return false
    if (this.violatesOpeningRule(x, y)) return false
    if (this.forbiddenChecker !== null) return this.forbiddenChecker(this.board, x, y, player)
    return true
  }

  /* 回傳是否成功，非法時不改變任何狀態 */
  play(x: number, y: number, player: number = this.currentPlayer): boolean {
    if (!this.isValidMove(x, y, player)) return false
    this.board[y][x] = player
    this.moves.push([x, y, player])
    this.roundCounter += 1
    return true
  }

  /* 回傳實際撤銷的手數，0 表示無棋可悔 */
  undo(count = 2): number {
    const undone = Math.min(count, this.moves.length)
    for (let i = 0; i < undone; i++) {
      const [x, y] = this.moves.pop()!
      this.board[y][x] = EMPTY
    }
    this.roundCounter = Math.max(1, this.roundCounter - undone)
    return undone
  }

  lastMove(): Move | null {
    return this.moves.length > 0 ? this.moves[this.moves.length - 1] : null
  }

  snapshot(): number[][] {
    return this.board.map((row) => row.slice())
  }
}
