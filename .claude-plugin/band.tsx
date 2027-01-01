// Live Orderfield band for Claude Code. Polls `of watch --json` every 2s only
// when `.orderfield/` exists in the workspace (zero model tokens).
import { execFile } from 'node:child_process'
import { existsSync } from 'node:fs'
import { join } from 'node:path'

type Child = {
  name: string
  state: string
  last?: string
  lines?: number[]
  tok_in?: number
  tok_out?: number
  usd?: number
}

type BoardItem = { gid: string; kind: string; by?: string; text: string }

type Snapshot = {
  root: string
  status: string
  counts: { done: number; total: number; open: number; fail: number }
  usage?: { tok_in?: number; tok_out?: number; usd?: number }
  budget?: { state: string; message?: string }
  children: Child[]
  board: BoardItem[]
}

const MARKS: Record<string, string> = {
  running: '●',
  reported: '·',
  failed: '▲',
  hung: '▲',
  lost: '▲',
  stopped: '○',
  amended: '○',
  budget: '▲',
}

export function pollSnapshot(cwd: string, ofBin = 'of'): Promise<Snapshot | null> {
  if (!existsSync(join(cwd, '.orderfield'))) return Promise.resolve(null)
  return new Promise(resolve => {
    execFile(ofBin, ['watch', '--json'], { cwd, timeout: 3000 }, (err, stdout) => {
      if (err || !stdout) return resolve(null)
      try {
        resolve(JSON.parse(stdout) as Snapshot)
      } catch {
        resolve(null)
      }
    })
  })
}

export function renderBand(snap: Snapshot, maxRows = 10): string[] {
  const lines = [snap.status]
  if (snap.budget?.state === 'warn' || snap.budget?.state === 'exceeded') {
    lines.push(`▲ ${snap.budget.message ?? snap.budget.state}`)
  }
  const kids = snap.children.slice(0, Math.max(1, maxRows - 3))
  for (const c of kids) {
    const mark = MARKS[c.state] ?? '◌'
    const cost = c.usd ? ` $${c.usd.toFixed(2)}` : ''
    lines.push(`${mark} ${c.name} [${c.state}] ${c.last ?? ''}${cost}`.trim())
  }
  const notes = snap.board.filter(n => n.kind === 'FAIL' || n.kind === 'FACT').slice(-2)
  for (const n of notes) {
    lines.push(`  [${n.gid} ${n.kind}] ${n.text}`)
  }
  return lines.slice(0, maxRows)
}

export const POLL_MS = 2000
