// 把請求轉成 C 函數呼叫，負責讀寫 WASM 記憶體
// 不依賴 Worker，測試可以在 Node 直接載入

import type { EngineModule } from '../wasm/engine.mjs'
import type { EngineRequest } from './engine'
import type { Board, Point } from './state'

// AI 每手的搜索節點上限，限制最長等待時間；與桌面版的 const.AI_NODE_LIMIT 相同
export const AI_NODE_LIMIT = 700_000

export class WasmEngine {
  readonly boardMax: number
  private readonly mod: EngineModule
  private readonly boardPtr: number   // BOARD_MAX x BOARD_MAX 個 int32
  private readonly outPtr: number     // aiRound 的 bestx、besty

  constructor(mod: EngineModule) {
    this.mod = mod
    this.boardMax = mod._getBoardMax()
    this.boardPtr = mod._malloc(this.boardMax * this.boardMax * 4)
    this.outPtr = mod._malloc(8)
  }

  // 程序層級的設定，reset 不會清掉；0 表示不限
  setNodeLimit(limit: number): void {
    this.mod._setNodeLimit(BigInt(limit))
  }

  handle(req: EngineRequest): unknown {
    const { mod, boardMax, boardPtr, outPtr } = this
    switch (req.type) {
      case 'reset':
        mod._initZobristTable()
        mod._initTranspositionTable()
        return undefined
      case 'aiMove': {
        this.writeBoard(req.board)
        mod._aiRound(boardPtr, req.ai, req.roundCounter, outPtr, outPtr + 4)
        const heap = mod.HEAP32
        const move: Point = [heap[outPtr >> 2], heap[(outPtr >> 2) + 1]]
        return move
      }
      case 'isNotForbidden':
        this.writeBoard(req.board)
        return mod._checkUnValid(boardPtr, req.x, req.y, req.player) === 1
      case 'forbiddenPoints': {
        this.writeBoard(req.board)
        const points: Point[] = []
        for (let y = 0; y < boardMax; y++) {
          for (let x = 0; x < boardMax; x++) {
            if (req.board[y][x] === 0 && mod._checkUnValid(boardPtr, x, y, 1) !== 1) points.push([x, y])
          }
        }
        return points
      }
      case 'checkWin':
        this.writeBoard(req.board)
        return mod._checkWin(boardPtr, 0, boardMax - 1, 0, boardMax - 1, req.player) !== 0
    }
  }

  // 記憶體成長後 HEAP32 會換成新的 view，每次都從 mod 重新取
  private writeBoard(board: Board): void {
    const heap = this.mod.HEAP32
    const base = this.boardPtr >> 2
    for (let y = 0; y < this.boardMax; y++) {
      for (let x = 0; x < this.boardMax; x++) heap[base + y * this.boardMax + x] = board[y][x]
    }
  }
}
