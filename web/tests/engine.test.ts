// Worker 出錯後 Engine 必須結束等待中的請求，並換一個新的 Worker

import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { Engine, type EngineRequest, type WorkerMessage } from '../src/game/engine'

class FakeWorker {
  static all: FakeWorker[] = []
  onmessage: ((e: { data: WorkerMessage }) => void) | null = null
  onerror: ((e: { message: string }) => void) | null = null
  terminated = false
  readonly sent: { id: number; request: EngineRequest }[] = []

  constructor() { FakeWorker.all.push(this) }
  postMessage(msg: { id: number; request: EngineRequest }): void { this.sent.push(msg) }
  terminate(): void { this.terminated = true }
  emit(data: WorkerMessage): void { this.onmessage?.({ data }) }
}

const board = [[0]]

async function createEngine(): Promise<[Engine, FakeWorker]> {
  const created = Engine.create()
  const worker = FakeWorker.all[0]
  worker.emit({ type: 'ready', boardMax: 15 })
  return [await created, worker]
}

beforeEach(() => {
  FakeWorker.all = []
  vi.stubGlobal('Worker', FakeWorker)
})
afterEach(() => { vi.unstubAllGlobals() })

it('Worker 崩潰時等待中的請求以錯誤結束', async () => {
  const [engine, worker] = await createEngine()
  const settled = vi.fn()
  engine.aiMove(board, 1, 9).catch((e: Error) => settled(e.message))
  worker.onerror?.({ message: 'crash' })
  await Promise.resolve()
  await Promise.resolve()
  expect(settled).toHaveBeenCalledWith('crash')
})

it('C 呼叫出錯後換新 Worker，並先建 Zobrist 表再送請求', async () => {
  const [engine, worker] = await createEngine()
  const failed = engine.aiMove(board, 1, 9).catch((e: Error) => e.message)
  worker.emit({ type: 'error', id: worker.sent[0].id, message: 'trap' })
  expect(await failed).toBe('trap')
  expect(worker.terminated).toBe(true)

  const result = engine.checkWin(board, 1)
  const next = FakeWorker.all[1]
  expect(next.sent.map((m) => m.request.type)).toEqual(['reset', 'checkWin'])
  next.emit({ type: 'ready', boardMax: 15 })
  next.emit({ type: 'result', id: next.sent[0].id, value: undefined })
  next.emit({ type: 'result', id: next.sent[1].id, value: true })
  expect(await result).toBe(true)
})

it('terminate 之後的請求直接失敗，不再開 Worker', async () => {
  const [engine] = await createEngine()
  engine.terminate()
  const outcome = await Promise.race([
    engine.checkWin(board, 1).catch((e: Error) => e.message),
    new Promise((resolve) => setTimeout(() => resolve('未結束'), 20)),
  ])
  expect(outcome).toBe('engine 已終止')
  expect(FakeWorker.all).toHaveLength(1)
})

it('載入失敗時關閉 Worker', async () => {
  const created = Engine.create().catch((e: Error) => e.message)
  const worker = FakeWorker.all[0]
  worker.emit({ type: 'loadError', message: '載入失敗' })
  expect(await created).toBe('載入失敗')
  expect(worker.terminated).toBe(true)
})
