import type { CSSProperties } from 'react'
import type { GameController } from '../game/controller'
import { BLACK, WHITE } from '../game/state'

const ROLES = [
  { player: BLACK, colour: 'black', main: '執黑', sub: '先手' },
  { player: WHITE, colour: 'white', main: '執白', sub: '後手' },
]

export function RoleSelect({ ctl }: { ctl: GameController }) {
  return (
    <div className="roles" role="group" aria-label="選擇執子" style={{ '--n': ctl.state.boardMax } as CSSProperties}>
      {ROLES.map(({ player, colour, main, sub }) => (
        <button key={player} type="button" className={`role ${colour}`} onClick={() => void ctl.chooseRole(player)}>
          <span className="role-main">{main}</span>
          <span>{sub}</span>
        </button>
      ))}
    </div>
  )
}
