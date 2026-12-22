// canPlace 決定哪些格子顯示落子預覽，條件與 pygame 版的 hover_cell 相同

import { expect, it } from 'vitest'
import { GameController, type GameEngine } from '../src/game/controller'
import type { Point } from '../src/game/state'

class QuietEngine implements GameEngine {
  forbidden: Point[] = []
  answer: ((move: Point) => void) | null = null
  async reset(): Promise<void> {}
  async forbiddenPoints(): Promise<Point[]> { return this.forbidden }
  async checkWin(): Promise<boolean> { return false }
  aiMove(): Promise<Point> { return new Promise((resolve) => { this.answer = resolve }) }
}

// 走完前三手，輪到執黑的玩家下第 5 手
async function afterOpening(engine: QuietEngine): Promise<GameController> {
  const ctl = new GameController(engine, 15, () => 0)
  await ctl.chooseRole(1)
  for (const [player, ai] of [[[7, 7], [8, 8]], [[6, 6], [9, 9]]] as [Point, Point][]) {
    await ctl.click(...player)
    engine.answer!(ai)
    await new Promise((resolve) => setTimeout(resolve, 0))
    await ctl.idle()
  }
  return ctl
}

it('選角色前不能落子', async () => {
  const ctl = new GameController(new QuietEngine(), 15, () => 0)
  await ctl.idle()
  expect(ctl.canPlace(7, 7)).toBe(false)
})

it('第一手只有正中心可以落子', async () => {
  const ctl = new GameController(new QuietEngine(), 15, () => 0)
  await ctl.chooseRole(1)
  expect(ctl.canPlace(7, 7)).toBe(true)
  expect(ctl.canPlace(6, 7)).toBe(false)
})

it('AI 思考中不能落子', async () => {
  const ctl = new GameController(new QuietEngine(), 15, () => 0)
  await ctl.chooseRole(1)
  await ctl.click(7, 7)
  expect(ctl.canPlace(8, 8)).toBe(false)
})

it('已有棋子的格子與禁手點不能落子', async () => {
  const engine = new QuietEngine()
  engine.forbidden = [[3, 3]]
  const ctl = await afterOpening(engine)
  expect(ctl.canPlace(7, 7)).toBe(false)
  expect(ctl.canPlace(3, 3)).toBe(false)
  expect(ctl.canPlace(4, 4)).toBe(true)
})

it('規則說明開啟時不能落子', async () => {
  const ctl = await afterOpening(new QuietEngine())
  await ctl.toggleRules()
  expect(ctl.canPlace(4, 4)).toBe(false)
})
