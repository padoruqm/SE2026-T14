import { mkdir, writeFile } from 'node:fs/promises'

const RESULTS_DIR = new URL('./results/', import.meta.url)

/** Save raw results as JSON under bench/results/ (git-ignored) and return the path. */
export async function saveResults(kind: string, data: unknown): Promise<string> {
  await mkdir(RESULTS_DIR, { recursive: true })
  const stamp = new Date().toISOString().replace(/[:.]/g, '-')
  const file = new URL(`${stamp}-${kind}.json`, RESULTS_DIR)
  await writeFile(file, `${JSON.stringify(data, null, 2)}\n`, 'utf-8')
  return file.pathname
}

export function markdownTable(header: string[], rows: (string | number)[][]): string {
  const line = (cells: (string | number)[]) => `| ${cells.join(' | ')} |`
  return [line(header), line(header.map(() => '---')), ...rows.map(line)].join('\n')
}

export const round = (value: number, digits = 0) => Number(value.toFixed(digits))

export const millions = (count: number | null) =>
  count === null ? '?' : `${(count / 1e6).toFixed(2)} M`
