// 節點上限有交給 C 端：Worker 載入時設定，且真的限制搜索節點數

/// <reference types="vite/client" />
import { afterEach, expect, it, vi } from 'vitest'
import { AI_NODE_LIMIT, WasmEngine } from '../src/game/wasm_engine'
import createEngine from '../src/wasm/engine.mjs'

vi.mock('../src/wasm/engine.mjs', { spy: true })
afterEach(() => { vi.unstubAllGlobals() })

it('超過上限就停止搜索，reset 不會清掉上限', async () => {
  const mod = await createEngine()
  const engine = new WasmEngine(mod)
  const board = Array.from({ length: engine.boardMax }, () => new Array<number>(engine.boardMax).fill(0))
  const c = Math.floor(engine.boardMax / 2)
  const stones = [[0, 0], [1, 1], [-2, 1], [2, -1], [-1, 3], [3, -2], [-3, -2], [1, 4]]
  stones.forEach(([dx, dy], i) => { board[c + dy][c + dx] = i % 2 + 1 })
  // 用掉六成上限後不再加深，節點數可能低於上限；中途停止時恰好是上限加一
  let stopped = 0
  for (let limit = 100n; limit <= 2000n; limit += 100n) {
    engine.setNodeLimit(Number(limit))
    engine.handle({ type: 'reset' })
    engine.handle({ type: 'aiMove', board, ai: 1, roundCounter: 9 })
    const nodes = mod._getSearchNodes()
    expect(nodes).toBeGreaterThan(0n)
    expect(nodes).toBeLessThanOrEqual(limit + 1n)
    if (nodes === limit + 1n) stopped++
  }
  expect(stopped).toBeGreaterThan(0)
})

it('Worker 在回報 ready 之前設定上限', async () => {
  const calls: unknown[] = []
  vi.stubGlobal('self', { postMessage: (msg: { type: string }) => calls.push(msg.type) })
  vi.mocked(createEngine).mockResolvedValueOnce({
    _getBoardMax: () => 15,
    _malloc: () => 0,
    _setNodeLimit: (limit: bigint) => calls.push(limit),
  } as unknown as Awaited<ReturnType<typeof createEngine>>)
  await import('../src/game/engine.worker')
  await vi.waitFor(() => expect(calls).toEqual([BigInt(AI_NODE_LIMIT), 'ready']))
  expect(AI_NODE_LIMIT).toBeGreaterThan(0)
})
