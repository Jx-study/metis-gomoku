import { useEffect, useState } from 'react'
import { Phase, type GameController } from '../game/controller'
import { BLACK, WHITE } from '../game/state'

const TICK_MS = 100

// AI 一手常不到 0.1 秒，只顯示整秒會一直是 0
function formatClock(seconds: number): string {
  const cs = Math.floor(seconds * 100)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${pad(Math.floor(cs / 6000))}:${pad(Math.floor(cs / 100) % 60)}.${pad(cs % 100)}`
}

function turnText(ctl: GameController): string {
  if (ctl.phase === Phase.AI) return `AI 思考中 ${ctl.turnElapsed().toFixed(1)}s`
  if (ctl.phase === Phase.PLAYER) return `本手 ${Math.floor(ctl.turnElapsed())}s`
  if (ctl.lastAiTime !== null) return `AI 耗時 ${ctl.lastAiTime.toFixed(2)}s`
  return ''
}

export function Status({ ctl, hint }: { ctl: GameController; hint: string | null }) {
  const started = ctl.phase !== Phase.ROLE_SELECT
  const running = ctl.phase === Phase.PLAYER || ctl.phase === Phase.AI
  const [, tick] = useState(0)
  useEffect(() => {
    if (!running) return
    const timer = setInterval(() => tick((v) => v + 1), TICK_MS)
    return () => clearInterval(timer)
  }, [running])

  return (
    <section className={started ? 'status' : 'status idle'}>
      <p className="notice" role="status">{hint ?? ctl.notice}</p>
      <ul className="players">
        {[BLACK, WHITE].map((colour) => (
          <li key={colour} className={running && ctl.state.currentPlayer === colour ? 'active' : undefined}>
            <span className={`stone ${colour === BLACK ? 'black' : 'white'}`} aria-hidden="true" />
            <span>{colour === BLACK ? '黑' : '白'}{ctl.player !== null && (ctl.player === colour ? ' 玩家' : ' AI')}</span>
            <span className="clock">{formatClock(ctl.colourTotal(colour))}</span>
          </li>
        ))}
      </ul>
      <p className="turn">
        <span>第 {ctl.roundCounter} 手</span>
        <span>{turnText(ctl)}</span>
      </p>
    </section>
  )
}
