// 主執行緒端的引擎介面，方法與 Python 的 Engine 一一對應
// C 呼叫全在 Worker 內依序執行，搜索中送來的請求排在搜索之後

import type { Board, Point } from './state'

export type { Board, Point }

export type EngineRequest =
  | { type: 'reset' }
  | { type: 'aiMove'; board: Board; ai: number; roundCounter: number }
  | { type: 'isNotForbidden'; board: Board; x: number; y: number; player: number }
  | { type: 'forbiddenPoints'; board: Board }
  | { type: 'checkWin'; board: Board; player: number }

export type WorkerMessage =
  | { type: 'ready'; boardMax: number }
  | { type: 'loadError'; message: string }
  | { type: 'result'; id: number; value: unknown }
  | { type: 'error'; id: number; message: string }

type Pending = { resolve: (value: unknown) => void; reject: (reason: Error) => void }

function spawnWorker(): Worker {
  return new Worker(new URL('./engine.worker.ts', import.meta.url), { type: 'module' })
}

export class Engine {
  readonly boardMax: number
  private worker: Worker | null = null   // 出錯後為 null，下次請求時重建
  private closed = false
  private readonly pending = new Map<number, Pending>()
  private nextId = 0

  private constructor(worker: Worker, boardMax: number) {
    this.boardMax = boardMax
    this.attach(worker)
  }

  // 等 WASM 載入完成才回傳，BOARD_MAX 由 getBoardMax() 讀出
  static create(): Promise<Engine> {
    const worker = spawnWorker()
    return new Promise((resolve, reject) => {
      const fail = (message: string) => {
        worker.terminate()
        reject(new Error(message))
      }
      worker.onmessage = (e: MessageEvent<WorkerMessage>) => {
        const msg = e.data
        if (msg.type === 'ready') resolve(new Engine(worker, msg.boardMax))
        else if (msg.type === 'loadError') fail(msg.message)
      }
      worker.onerror = (e) => fail(e.message || 'engine worker 載入失敗')
    })
  }

  reset(): Promise<void> {
    return this.call({ type: 'reset' })
  }

  // 範圍/空位/開局規則由 GameState 先行過濾，進到這裡的座標保證在盤內
  isNotForbidden(board: Board, x: number, y: number, player: number): Promise<boolean> {
    return this.call({ type: 'isNotForbidden', board, x, y, player })
  }

  // 黑棋下了會判負的空點
  forbiddenPoints(board: Board): Promise<Point[]> {
    return this.call({ type: 'forbiddenPoints', board })
  }

  checkWin(board: Board, player: number): Promise<boolean> {
    return this.call({ type: 'checkWin', board, player })
  }

  /* 無合法走法時回傳 [-1, -1]，呼叫端應視為和局 */
  aiMove(board: Board, ai: number, roundCounter: number): Promise<Point> {
    return this.call({ type: 'aiMove', board, ai, roundCounter })
  }

  terminate(): void {
    this.closed = true
    this.discard('engine 已終止')
  }

  private attach(worker: Worker): void {
    this.worker = worker
    worker.onmessage = (e: MessageEvent<WorkerMessage>) => this.settle(e.data)
    worker.onerror = (e) => this.discard(e.message || 'engine worker 錯誤')
  }

  // C 呼叫中途失敗會留下不一致的全域狀態，整個 Worker 丟棄不再沿用
  private discard(message: string): void {
    this.worker?.terminate()
    this.worker = null
    const pending = [...this.pending.values()]
    this.pending.clear()
    for (const p of pending) p.reject(new Error(message))
  }

  // 新 Worker 的 Zobrist 表是空的，其他請求之前必須先 reset
  private respawn(): Worker {
    const worker = spawnWorker()
    this.attach(worker)
    const request: EngineRequest = { type: 'reset' }
    worker.postMessage({ id: this.nextId++, request })
    return worker
  }

  private call<T>(request: EngineRequest): Promise<T> {
    if (this.closed) return Promise.reject(new Error('engine 已終止'))
    const worker = this.worker ?? this.respawn()
    const id = this.nextId++
    return new Promise<T>((resolve, reject) => {
      this.pending.set(id, { resolve: resolve as (value: unknown) => void, reject })
      worker.postMessage({ id, request })
    })
  }

  private settle(msg: WorkerMessage): void {
    if (msg.type === 'ready') return
    if (msg.type !== 'result') {
      this.discard(msg.message)
      return
    }
    this.pending.get(msg.id)?.resolve(msg.value)
    this.pending.delete(msg.id)
  }
}
