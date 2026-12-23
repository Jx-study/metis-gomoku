// 規則說明有 Python 與 TS 兩份，內容必須相同

import { readFileSync } from 'node:fs'
import { expect, it } from 'vitest'
import { RULES_TEXT } from '../src/game/rules_text'

it('規則文字與 pygame 版相同', () => {
  const source = readFileSync(new URL('../../src/gomoku_ui.py', import.meta.url), 'utf-8')
  const block = source.match(/^RULES_TEXT = \[\r?\n([\s\S]*?)^\]/m)![1]
  expect([...block.matchAll(/^ {4}"(.*)",\r?$/gm)].map((m) => m[1])).toEqual(RULES_TEXT)
})
