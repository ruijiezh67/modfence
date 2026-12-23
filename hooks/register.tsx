// modfence inside Claude Code: no page to open. A thin layer over the Python core (plugin/cli.py), which keeps every
// rule; this file only shows the place and asks the person in Claude Code's own question card.
import { atom, read, update } from 'claude-code'
import type { Register } from 'claude-code'

import type { Place, Question } from '../types'

const EDITS = new Set(['Edit', 'Write', 'MultiEdit', 'NotebookEdit'])
const place = atom({ plugin: 'modfence', key: 'place' } as const, null, { shape: 'place-3' })  // place-2: + overlap; place-3: + warn

// the first Python 3.10+ on PATH: `python` (Windows, conda), else `python3` (macOS and most Linux have no `python`),
// else Windows' `py` launcher; a Microsoft Store stub that only opens the store fails the check
let interpreter: Promise<string> | null = null
function python($: any): Promise<string> {
  interpreter ??= (async () => {
    for (const c of ['python', 'python3', 'py']) {
      try {
        const r = await $.process.run([c, '-S', '-c', 'import sys; sys.exit(sys.version_info < (3, 10))'], { timeoutMs: 10000 })
        if (r.exitCode === 0) return c
      } catch {
        // not on PATH: try the next name
      }
    }
    return 'python'
  })()
  return interpreter
}

// the Python core, as the classic hooks run it (-S skips site packages for a faster start), with the variables a hook
// gets: CLAUDE_CODE_SESSION_ATTENDED among them, so the core knows when nobody can be asked
async function py($: any, args: string[], stdin?: string) {
  return $.process.run([await python($), '-S', `${$.plugin.root}/plugin/cli.py`, ...args],
    { stdin, timeoutMs: 20000, env: await $.process.hookEnv() })
}

// the folder holding .modfence/fence.json, at or above `start` (the session's directory by default)
async function project($: any, start?: string): Promise<string | null> {
  let d: string = (start ?? await $.session.cwd()).replace(/\\/g, '/')
  for (;;) {
    if (await $.fs.exists(`${d}/.modfence/fence.json`)) return d
    const up = d.replace(/\/[^/]*$/, '')
    if (up === d || up === '') return null
    d = up
  }
}

// what the band shows: this conversation's place, as the UserPromptSubmit hook (jit) picked it, and after a turn what
// its change shows that the person should look at (an ask with no change, a change nobody asked for, a removed test)
async function refresh($: any) {
  const root = await project($)
  let next: Place | null = null
  if (root) {
    try {
      const f = JSON.parse(await $.fs.read(`${root}/.modfence/fence.json`))
      const mine = (f.sessions ?? {})[await $.session.id()]
      const label: string = (mine ?? (f.by === 'jit' || f.by === 'map' ? null : f))?.label ?? ''
      const band = JSON.parse((await py($, ['band', '--session', await $.session.id(), root])).stdout || '{}')
      const overlap: string[] = band.overlap ?? [], warn: string = band.warn ?? ''
      if (label || overlap.length || warn) next = { label, overlap, warn }
    } catch {
      next = null // no fence yet, or one being rewritten: the band waits for the next prompt
    }
  }
  await update($, place, () => next)
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    await $.command.register({
      name: 'modfence-undo',
      description: 'Put back every edit the agent made in a module outside where its task started',
      argumentHint: '<module>',
      immediate: true,
    })
    return next(e)
  })

  on('prompt.submit', async ($, e, next) => {
    const done = await next(e) // the classic UserPromptSubmit hook picks the place first
    void refresh($).catch(() => {}) // in the background: the band call takes about a second, the prompt never waits on it
    return done
  }).catch(($, e, next) => next(e)) // the band failing never holds a prompt: next(e) replays what already ran

  on('turn.complete', async ($, e, next) => {
    const done = await next(e) // after a turn's edits: a file another conversation also changed shows now
    if (!e.agentId) void refresh($).catch(() => {}) // the main loop's turns only: a subagent's end changes no band
    return done
  }).catch(($, e, next) => next(e))

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const p = await read($, place)
    if (!p || e.props.hasSurvey) return next(e)
    const { Box, Text } = $.ui.resolve(e)
    const shared = p.overlap.length ? ` · another conversation also changed ${p.overlap.slice(0, 3).join(', ')}` : ''
    return (
      <Box flexDirection="column">
        <Text dimColor>modfence · this task starts in {p.label || 'no picked part'}{shared}</Text>
        {p.warn ? <Text color="warning">modfence · look: {p.warn}</Text> : null}
      </Box>
    )
  })

  // the first edit in another module: ask here, in Claude Code's own card, instead of on a page
  on('tool.call', async ($, e: any, next) => {
    const file: string | undefined = e.file_path ?? e.notebook_path
    if (!EDITS.has(e.tool) || !file) return next(e)
    // no fence above the file or the session: nothing can be asked, so no Python start (about 0.2 s) on every edit
    if (!(await project($, file.replace(/[\\/][^\\/]*$/, ''))) && !(await project($))) return next(e)
    const event = {
      session_id: await $.session.id(), cwd: await $.session.cwd(), tool_name: e.tool,
      tool_input: { file_path: file }, ...(e.agentId ? { agent_id: e.agentId } : {}),
    }
    const q: Question = JSON.parse((await py($, ['question'], JSON.stringify(event))).stdout || '{}')
    if (!q.id) return next(e) // nothing to ask: the guard beneath decides as always
    const pick = await $.ui.ask(q.ask, { options: q.options, header: 'modfence' })
    const k = q.options.indexOf(pick)
    if (k === 2) {
      // "Tell me why first": nothing recorded, so the next try asks again, after the agent has said why
      return { deny: `modfence: the user wants to know why first. Say in one line why this task needs ${q.module}, then try the edit again; they will be asked again.` }
    }
    await py($, ['mod', 'answer', '--project', q.root, q.id, ...(k < 0 ? ['--text', pick] : [String(k)])])
    return next(e) // the guard reads the answer: yes passes, no and the person's own words come back to the agent
  }).catch(($, e, next) => next(e)) // dismissed, a -p run, or python missing: the guard beneath decides, as without the mod

  on('command.run', { command: 'modfence-undo' }, async ($, e) => {
    const module = e.args.trim()
    const root = await project($)
    if (!module || !root) return { text: 'Usage: /modfence-undo <module>, in a project modfence follows.', isTextDisplayOnly: true }
    const r = await py($, ['undo', '--module', module, root])
    const out = JSON.parse(r.stdout || '{"paths": []}')
    if (!out.paths?.length) return { text: `Nothing to undo in ${module}.`, isTextDisplayOnly: true }
    return {
      text: `Put back ${out.paths.join(', ')}.`,  // Claude Code names the plugin before it
      context: [`modfence: the user undid your edits in ${module} (${out.paths.join(', ')}); those files are closed to you until they name them.`],
    }
  })
}
