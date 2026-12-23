// WASM 引擎對拍：原生引擎當場算出答案，兩邊必須相同
// 需要先執行 build.py 與 build_wasm.py，兩邊都要用同一份 C 原始碼編譯

import { execFileSync } from 'node:child_process'
import { existsSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { beforeAll, describe, expect, it } from 'vitest'
import { WasmEngine } from '../src/game/wasm_engine'
import createEngine from '../src/wasm/engine.mjs'

interface Position {
  name: string
  moves: [x: number, y: number, player: number][]
  won: boolean
  forbidden: [number, number][]
  ai_move: [number, number] | null   // 已分出勝負時為 null
}

interface Answers {
  board_max: number
  positions: Position[]
}

const SRC_DIR = fileURLToPath(new URL('../../src/', import.meta.url))
const LIB_NAME = { win32: 'ai.dll', darwin: 'ai.dylib' }[process.platform as string] ?? 'ai.so'
const PYTHON = process.platform === 'win32' ? 'python' : 'python3'

// 本機沒編原生引擎時略過；CI 不略過，缺檔就直接失敗
const skip = !process.env.CI && !existsSync(SRC_DIR + LIB_NAME)
const data: Answers = skip
  ? { board_max: 0, positions: [] }
  : JSON.parse(execFileSync(PYTHON, [SRC_DIR + 'utils/native_answers.py'], { encoding: 'utf-8' }))

let engine: WasmEngine
beforeAll(async () => { engine = new WasmEngine(await createEngine()) })

it.skipIf(skip)('棋盤大小與原生引擎相同', () => {
  expect(data.positions.length).toBeGreaterThan(0)
  expect(engine.boardMax).toBe(data.board_max)
})

describe.each(data.positions)('$name', ({ moves, won, forbidden, ai_move }) => {
  const board = Array.from({ length: data.board_max }, () => new Array<number>(data.board_max).fill(0))
  for (const [x, y, player] of moves) board[y][x] = player

  it('與原生引擎一致', () => {
    const lastPlayer = moves[moves.length - 1][2]
    expect(engine.handle({ type: 'checkWin', board, player: lastPlayer })).toBe(won)
    expect(engine.handle({ type: 'forbiddenPoints', board })).toEqual(forbidden)
    if (ai_move === null) return
    engine.handle({ type: 'reset' })
    const ai = moves.length % 2 + 1
    expect(engine.handle({ type: 'aiMove', board, ai, roundCounter: moves.length + 1 })).toEqual(ai_move)
  }, 30_000)
})
