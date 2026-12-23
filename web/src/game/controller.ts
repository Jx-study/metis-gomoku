// 遊戲流程，行為照抄 src/Gomoku.py 的 GameController，不 import React
// 引擎是非同步的，所有操作排進同一條 chain 依序執行，等同 pygame 事件迴圈逐一處理

import { BLACK, GameState, type Board, type Point } from './state'

export const Phase = {
  ROLE_SELECT: 'role',
  PLAYER: 'player',
  AI: 'ai',
  OVER: 'over',
} as const
export type Phase = (typeof Phase)[keyof typeof Phase]

export const AI_RETRY = 3   // AI 回傳非法走法的容忍次數

// 前三手限制落點，輪到玩家時提示範圍
const OPENING_HINTS: Record<number, string> = {
  1: '第 1 手請下在正中心',
  2: '第 2 手請下在中心 3x3 框內',
  3: '第 3 手請下在中心 5x5 框內',
}

// engine.ts 的 Engine 符合這個介面，測試可換成假引擎
export interface GameEngine {
  reset(): Promise<void>
  forbiddenPoints(board: Board): Promise<Point[]>
  checkWin(board: Board, player: number): Promise<boolean>
  aiMove(board: Board, ai: number, roundCounter: number): Promise<Point>
}

// 含 (x, y) 且同色連成五子以上的那條線；沒有則回傳空陣列
export function findFive(board: Board, x: number, y: number): Point[] {
  const color = board[y][x]
  if (color === 0) return []
  const n = board.length
  for (const [dx, dy] of [[1, 0], [0, 1], [1, 1], [1, -1]]) {
    const line: Point[] = [[x, y]]
    for (const sign of [1, -1]) {
      let cx = x + sign * dx
      let cy = y + sign * dy
      while (cx >= 0 && cx < n && cy >= 0 && cy < n && board[cy][cx] === color) {
        line.push([cx, cy])
        cx += sign * dx
        cy += sign * dy
      }
    }
    if (line.length >= 5) return line
  }
  return []
}

export class GameController {
  readonly state: GameState
  phase: Phase = Phase.ROLE_SELECT
  player: number | null = null
  ai: number | null = null
  aiRetry = AI_RETRY
  forbidden: Point[] = []     // 畫面上的禁手標記，只在玩家執黑的回合計算
  winLine: Point[] = []
  moveTimes: number[] = []    // 與 state.moves 等長，每手耗時（秒）
  lastAiTime: number | null = null
  turnStart = 0
  notice = ''
  showRules = false

  private readonly engine: GameEngine
  private readonly clock: () => number
  // 目前盤面上黑棋的禁手點，每個黑棋回合開始時向引擎取一次
  // 空格上的 checkUnValid 對白棋恆為合法，所以禁手檢查查這張表即可，不必同步呼叫 C
  private blackForbidden = new Set<number>()
  private chain: Promise<void> = Promise.resolve()
  private readonly listeners = new Set<() => void>()
  private version = 0

  constructor(engine: GameEngine, boardMax: number, clock: () => number = () => performance.now() / 1000) {
    this.engine = engine
    this.clock = clock
    this.state = new GameState(boardMax, (_board, x, y, player) =>
      player !== BLACK || !this.blackForbidden.has(y * boardMax + x))
    this.resetFields()
    void this.enqueue(() => this.engine.reset())
  }

  // 手數只有一份真實來源（GameState）
  get roundCounter(): number {
    return this.state.roundCounter
  }

  // 搜索無法中途喊停，AI 思考中不能動盤面或引擎
  // 盤上沒有玩家的棋時悔棋只會撤掉 AI 的棋，AI 隨即重下同一手
  get canUndo(): boolean {
    return (this.phase === Phase.PLAYER || this.phase === Phase.OVER)
      && this.state.moves.some(([, , mover]) => mover === this.player)
  }

  get canRestart(): boolean {
    return this.phase !== Phase.AI
  }

  // 玩家這一手受限的方框半徑，畫面據此標出範圍；null 表示不標
  get limitRadius(): number | null {
    return this.phase === Phase.PLAYER ? this.state.openingBoxRadius() : null
  }

  // 玩家可以落子的格子，落子預覽與點擊共用
  canPlace(x: number, y: number): boolean {
    return this.phase === Phase.PLAYER && !this.showRules && this.isOpen(x, y)
  }

  // 給 React 的 useSyncExternalStore：每個操作結束後通知一次
  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener)
    return () => this.listeners.delete(listener)
  }

  getVersion = (): number => this.version

  // 等目前排隊的操作全部跑完
  idle(): Promise<void> {
    return this.chain
  }

  chooseRole(player: number): Promise<void> {
    return this.enqueue(() => {
      if (this.phase !== Phase.ROLE_SELECT) return
      this.player = player
      this.ai = 3 - player
      return this.nextTurn()
    })
  }

  click(x: number, y: number): Promise<void> {
    return this.enqueue(async () => {
      if (this.canPlace(x, y) && this.state.play(x, y, this.player!)) {
        await this.commit(x, y, this.player!)
      }
    })
  }

  clickOffBoard(): Promise<void> {
    return this.enqueue(() => {
      if (this.phase === Phase.PLAYER && !this.showRules) this.notice = '請點擊棋盤內有效位置'
    })
  }

  undo(): Promise<void> {
    return this.enqueue(async () => {
      if (this.phase !== Phase.PLAYER && this.phase !== Phase.OVER) return
      if (!this.canUndo) {
        this.notice = '沒有可以悔棋的步數'
        return
      }
      // roundCounter 由 GameState.undo() 依實際撤銷手數回捲，這裡不能自行調整
      const undone = this.state.undo(2)
      this.moveTimes.splice(this.moveTimes.length - undone)
      this.winLine = []
      // 從終局悔回來時計數可能已歸零，不還原的話 === 0 的判定永遠不再成立
      this.aiRetry = AI_RETRY
      await this.nextTurn()
    })
  }

  restart(): Promise<void> {
    return this.enqueue(async () => {
      if (!this.canRestart) return
      this.resetFields()
      await this.engine.reset()
      this.notice = '重新開始遊戲'
    })
  }

  toggleRules(): Promise<void> {
    return this.enqueue(() => {
      this.showRules = !this.showRules
    })
  }

  colourTotal(colour: number): number {
    let total = 0
    this.state.moves.forEach(([, , mover], i) => {
      if (mover === colour) total += this.moveTimes[i]
    })
    return total
  }

  turnElapsed(): number {
    if (this.phase === Phase.PLAYER || this.phase === Phase.AI) return this.clock() - this.turnStart
    return 0
  }

  private resetFields(): void {
    this.state.reset()
    this.phase = Phase.ROLE_SELECT
    this.player = this.ai = null
    this.aiRetry = AI_RETRY
    this.forbidden = []
    this.blackForbidden = new Set()
    this.winLine = []
    this.moveTimes = []
    this.lastAiTime = null
    this.turnStart = this.clock()
    this.notice = '請選擇執黑或執白'
  }

  // 引擎可能在落子後、換手前失敗，直接中止對局，否則玩家能連下兩顆同色
  private enqueue(op: () => void | Promise<void>): Promise<void> {
    this.chain = this.chain.then(op).catch((err) => {
      console.error('GameController:', err)
      this.finish('引擎發生錯誤，遊戲中止')
    }).then(() => this.emit())
    return this.chain
  }

  private emit(): void {
    this.version += 1
    for (const listener of this.listeners) listener()
  }

  private async nextTurn(): Promise<void> {
    this.turnStart = this.clock()
    this.forbidden = []
    const n = this.state.boardMax
    // 盤面下滿、無人連五：和局；已無空格時不能再啟動 AI 搜索
    if (this.state.moves.length === n * n) {
      this.finish('棋盤下滿，和局!')
      return
    }
    if (this.state.currentPlayer === BLACK) {
      const points = await this.engine.forbiddenPoints(this.state.board)
      this.blackForbidden = new Set(points.map(([x, y]) => y * n + x))
      if (this.player === BLACK) this.forbidden = points
    }
    if (this.state.currentPlayer === this.ai) {
      this.startAi()
      return
    }
    this.phase = Phase.PLAYER
    this.notice = OPENING_HINTS[this.roundCounter] ?? '玩家正在下棋...'
    if (this.player === BLACK && !this.state.board.some((row, y) => row.some((_, x) => this.isOpen(x, y)))) {
      this.finish('黑棋沒有可以下的位置，和局!')
    }
  }

  private isOpen(x: number, y: number): boolean {
    return this.state.inBounds(x, y) && this.state.isEmpty(x, y)
      && !this.state.violatesOpeningRule(x, y)
      && !this.forbidden.some(([fx, fy]) => fx === x && fy === y)
  }

  // 搜索不排進 chain，否則思考中規則說明等操作也要等搜索結束
  private startAi(): void {
    this.phase = Phase.AI
    this.notice = 'AI正在下棋...'
    const board = this.state.snapshot()
    // 例外也要送回結果，否則控制器永遠停在 AI 回合
    this.engine.aiMove(board, this.ai!, this.roundCounter)
      .then((move): Point | null => move, (err) => {
        console.error('aiMove:', err)
        return null
      })
      .then((move) => this.enqueue(() => this.applyAiMove(move)))
  }

  private async applyAiMove(move: Point | null): Promise<void> {
    if (this.phase !== Phase.AI) return
    this.lastAiTime = this.clock() - this.turnStart
    if (move === null) {
      this.finish('AI 無法下棋，遊戲中止')
      return
    }
    const [x, y] = move
    // 哨兵值：無合法走法（例如僅存空格對黑棋是禁手），判和局
    if (x === -1 && y === -1) {
      this.finish('AI 無合法走法，和局!')
      return
    }
    if (this.state.play(x, y, this.ai!)) {
      await this.commit(x, y, this.ai!)
      return
    }
    // AI 回傳非法座標時重新搜索，次數用完才中止
    this.aiRetry -= 1
    console.warn(`[BUG] AI returned invalid move (${x}, ${y}) at round ${this.roundCounter}`)
    if (this.aiRetry === 0) this.finish('AI 無法產生合法走法，遊戲中止')
    else this.startAi()
  }

  private finish(notice: string): void {
    this.phase = Phase.OVER
    this.notice = notice
    this.forbidden = []
  }

  // 落子已通過檢查：記錄耗時、判勝負、換手
  private async commit(x: number, y: number, mover: number): Promise<void> {
    this.moveTimes.push(this.clock() - this.turnStart)
    if (await this.engine.checkWin(this.state.board, mover)) {
      this.winLine = findFive(this.state.board, x, y)
      this.finish(mover === this.ai
        ? `AI花了${Math.floor(this.roundCounter / 2)}手才勝利!`
        : '恭喜玩家!')
      return
    }
    await this.nextTurn()
  }
}
