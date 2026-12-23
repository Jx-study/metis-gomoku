// 共用情境：與 src/tests/test_scenarios.py 跑同一批 JSON，假引擎行為與 Python 端一致

import { readdirSync, readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import { findFive, GameController, type GameEngine } from '../src/game/controller'
import type { Board, Point } from '../src/game/state'

type Step =
  | { op: 'choose_role'; player: number; expect: Expect }
  | { op: 'click'; x: number; y: number; expect: Expect }
  | { op: 'ai_move'; move: [number, number] | null; expect: Expect }
  | { op: 'undo' | 'restart' | 'toggle_rules'; expect: Expect }

type Expect = Record<string, unknown>

interface Scenario {
  description: string
  board_max: number
  forbidden?: [number, number][]
  steps: Step[]
}

const REQUIRED = ['phase', 'round', 'chances', 'moves', 'notice', 'can_undo']
const SCENARIO_DIR = fileURLToPath(new URL('../../src/tests/scenarios/', import.meta.url))
const files = readdirSync(SCENARIO_DIR).filter((f) => f.endsWith('.json')).sort()

type Deferred = { resolve: (move: Point) => void; reject: (err: Error) => void }

class ScenarioEngine implements GameEngine {
  readonly pending: Deferred[] = []
  private readonly forbidden: [number, number][]

  constructor(forbidden: [number, number][]) {
    this.forbidden = forbidden
  }

  async reset(): Promise<void> {}

  async forbiddenPoints(board: Board): Promise<Point[]> {
    return this.forbidden.filter(([x, y]) => board[y][x] === 0)
  }

  async checkWin(board: Board, player: number): Promise<boolean> {
    return board.some((row, y) => row.some((c, x) => c === player && findFive(board, x, y).length > 0))
  }

  aiMove(): Promise<Point> {
    return new Promise((resolve, reject) => this.pending.push({ resolve, reject }))
  }
}

const sortPoints = (points: readonly Point[]) =>
  points.map(([x, y]) => [x, y]).sort((a, b) => a[0] - b[0] || a[1] - b[1])

function observe(ctl: GameController): Expect {
  return {
    phase: ctl.phase,
    round: ctl.roundCounter,
    chances: ctl.chances,
    moves: ctl.state.moves.map((m) => [...m]),
    notice: ctl.notice,
    can_undo: ctl.canUndo,
    ai_retry: ctl.aiRetry,
    can_restart: ctl.canRestart,
    show_rules: ctl.showRules,
    forbidden: sortPoints(ctl.forbidden),
    win_line: sortPoints(ctl.winLine),
  }
}

// aiMove 的結果經過幾層 then 才排進 chain，先讓 microtask 跑完
const flush = () => new Promise((resolve) => setTimeout(resolve, 0))

async function runStep(ctl: GameController, engine: ScenarioEngine, step: Step): Promise<void> {
  switch (step.op) {
    case 'choose_role':
      return ctl.chooseRole(step.player)
    case 'click':
      return ctl.click(step.x, step.y)
    case 'ai_move': {
      const search = engine.pending.shift()
      if (!search) throw new Error('ai_move 時沒有進行中的 AI 搜索')
      if (step.move === null) search.reject(new Error('情境指定 AI 拋例外'))
      else search.resolve(step.move)
      await flush()
      return ctl.idle()
    }
    case 'undo':
      return ctl.undo()
    case 'restart':
      return ctl.restart()
    case 'toggle_rules':
      return ctl.toggleRules()
  }
}

it('情境檔存在', () => {
  expect(files.length).toBeGreaterThan(0)
})

describe.each(files)('%s', (file) => {
  const scenario: Scenario = JSON.parse(readFileSync(SCENARIO_DIR + file, 'utf-8'))

  it(scenario.description, async () => {
    const engine = new ScenarioEngine(scenario.forbidden ?? [])
    const ctl = new GameController(engine, scenario.board_max, () => 0)
    await ctl.idle()
    for (const [i, step] of scenario.steps.entries()) {
      await runStep(ctl, engine, step)
      const missing = REQUIRED.filter((k) => !(k in step.expect))
      expect(missing, `第 ${i} 步缺少 expect 欄位`).toEqual([])
      const actual = observe(ctl)
      const picked = Object.fromEntries(Object.keys(step.expect).map((k) => [k, actual[k]]))
      expect(picked, `第 ${i} 步（${step.op}）`).toEqual(step.expect)
    }
  })
})
