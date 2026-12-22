// 引擎呼叫失敗時控制器必須中止對局，不能停在可落子的狀態

import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { GameController, Phase, type GameEngine } from '../src/game/controller'
import type { Point } from '../src/game/state'

const NOTICE = '引擎發生錯誤，遊戲中止'

// failing 指定的方法會拋例外，aiMove 永遠不回傳
class FailingEngine implements GameEngine {
  failing: keyof GameEngine | null = null

  private check(method: keyof GameEngine): void {
    if (this.failing === method) throw new Error('trap')
  }

  async reset(): Promise<void> { this.check('reset') }
  async forbiddenPoints(): Promise<Point[]> { this.check('forbiddenPoints'); return [] }
  async checkWin(): Promise<boolean> { this.check('checkWin'); return false }
  aiMove(): Promise<Point> { return new Promise(() => {}) }
}

beforeEach(() => { vi.spyOn(console, 'error').mockImplementation(() => {}) })
afterEach(() => { vi.restoreAllMocks() })

it('checkWin 失敗後不能再落子，避免同色連下兩顆', async () => {
  const engine = new FailingEngine()
  const ctl = new GameController(engine, 15, () => 0)
  await ctl.chooseRole(1)
  engine.failing = 'checkWin'
  await ctl.click(7, 7)
  expect(ctl.phase).toBe(Phase.OVER)
  expect(ctl.notice).toBe(NOTICE)

  engine.failing = null
  await ctl.click(8, 8)
  expect(ctl.state.moves).toEqual([[7, 7, 1]])
})

it('引擎恢復後可以重新開始', async () => {
  const engine = new FailingEngine()
  const ctl = new GameController(engine, 15, () => 0)
  engine.failing = 'forbiddenPoints'
  await ctl.chooseRole(1)
  expect(ctl.phase).toBe(Phase.OVER)

  engine.failing = null
  await ctl.restart()
  expect(ctl.phase).toBe(Phase.ROLE_SELECT)
})

it('重新開始時引擎失敗也進入中止狀態', async () => {
  const engine = new FailingEngine()
  const ctl = new GameController(engine, 15, () => 0)
  engine.failing = 'reset'
  await ctl.restart()
  expect(ctl.phase).toBe(Phase.OVER)
  expect(ctl.notice).toBe(NOTICE)
})
