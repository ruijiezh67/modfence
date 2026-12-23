import { expect, test } from 'claude-code/testing'

const BAND = { plugin: 'modfence', component: 'AbovePrompt', props: { hasSurvey: false } } as const

test('the band names where the task starts, on every surface', async ($, on) => {
  on('state.get', () => ({ value: { value: { shape: 'place-3', value: { label: 'cart', overlap: [], warn: '' } }, version: 1 } }))
  for (const surface of ['terminal', 'desktop', 'vscode'] as const) {
    const ui = await $.ui.mount({ ...BAND, surface } as any)
    expect((await ui.find({ type: 'Text', text: /starts in/ }))?.text).toBe('modfence · this task starts in cart')
    await ui.unmount()
  }
})

test('the band says when another conversation changed the same file', async ($, on) => {
  on('state.get', () => ({ value: { value: { shape: 'place-3', value: { label: 'cart', overlap: ['cart/basket.py'], warn: '' } }, version: 1 } }))
  const ui = await $.ui.mount({ ...BAND, surface: 'vscode' } as any)
  expect((await ui.find({ type: 'Text', text: /another conversation/ }))?.text)
    .toBe('modfence · this task starts in cart · another conversation also changed cart/basket.py')
  await ui.unmount()
})

test('after a turn the band says what the change shows to look at', async ($, on) => {
  on('state.get', () => ({ value: { value: { shape: 'place-3', value: { label: 'storage', overlap: [], warn: 'removed tests: test_create_dirs()' } }, version: 1 } }))
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' } as any)
  expect((await ui.find({ type: 'Text', text: /look:/ }))?.text).toBe('modfence · look: removed tests: test_create_dirs()')
  await ui.unmount()
})

test('an edit that raises no question goes on untouched', async ($, on) => {
  const ran: string[][] = []
  on('session.id', () => ({ value: 's1' }))
  on('session.cwd', () => ({ value: '/p' }))
  on('process.hookEnv', () => ({ value: { CLAUDE_CODE_SESSION_ATTENDED: '1' } }))
  on('fs.exists', (_, e: any) => ({ value: /[\\/]p[\\/]\.modfence[\\/]fence\.json$/.test(e.path) }))
  on('process.run', (_, e: any) => {
    if (!e.argv.includes('-c')) ran.push(e.argv)  // the interpreter probe aside
    return { value: { exitCode: 0, stdout: '{}', stderr: '' } as any }
  })
  on('tool.call', () => ({ result: { text: 'edited' } }))
  const r: any = await $.tool.call({ tool: 'Edit', file_path: '/p/app/core/values.py', old_string: 'a', new_string: 'b' } as any)
  expect(r.deny).toBeUndefined()
  expect(ran.map(a => a.slice(-1)[0])).toEqual(['question'])
})

test('a crossing is asked in the card and the answer is written back', async ($, on) => {
  const ran: string[][] = []
  on('session.id', () => ({ value: 's1' }))
  on('session.cwd', () => ({ value: '/p' }))
  on('process.hookEnv', () => ({ value: { CLAUDE_CODE_SESSION_ATTENDED: '1' } }))
  on('fs.exists', (_, e: any) => ({ value: /[\\/]p[\\/]\.modfence[\\/]fence\.json$/.test(e.path) }))
  const q = { id: 'cross-api-1', ask: 'May I change api? I started in core.', options: ['Yes, change api', 'No, stay in core', 'Tell me why first'], module: 'api', root: '/p' }
  on('process.run', (_, e: any) => {
    if (!e.argv.includes('-c')) ran.push(e.argv)  // the interpreter probe aside
    return { value: { exitCode: 0, stdout: e.argv.includes('question') ? JSON.stringify(q) : 'answered', stderr: '' } as any }
  })
  on('tool.call', (_, e: any) =>  // $.ui.ask is a call of AskUserQuestion: the person picks "No"
    e.tool === 'AskUserQuestion' ? { result: { answers: { [q.ask]: 'No, stay in core' } } } : { result: { text: 'edited' } })
  await $.tool.call({ tool: 'Edit', file_path: '/p/app/api/handlers.py', old_string: 'a', new_string: 'b' } as any)
  expect(ran[1]!.slice(-5)).toEqual(['answer', '--project', '/p', 'cross-api-1', '1'])
})

test('with no `python` on PATH the core runs on `python3`', async ($, on) => {
  const ran: string[][] = []
  on('session.id', () => ({ value: 's1' }))
  on('session.cwd', () => ({ value: '/p' }))
  on('process.hookEnv', () => ({ value: {} }))
  on('fs.exists', () => ({ value: true }))
  on('process.run', (_, e: any) => {
    if (e.argv[0] === 'python') throw new Error('spawn python failed: ENOENT')
    ran.push(e.argv)
    return { value: { exitCode: 0, stdout: '{}', stderr: '' } as any }
  })
  on('tool.call', () => ({ result: { text: 'edited' } }))
  await $.tool.call({ tool: 'Edit', file_path: '/p/app/core/values.py', old_string: 'a', new_string: 'b' } as any)
  expect(ran.at(-1)![0]).toBe('python3')
})

test('an edit where no fence is set starts no Python at all', async ($, on) => {
  const ran: string[][] = []
  on('session.id', () => ({ value: 's1' }))
  on('session.cwd', () => ({ value: '/elsewhere' }))
  on('fs.exists', () => ({ value: false }))
  on('process.run', (_, e: any) => {
    ran.push(e.argv)
    return { value: { exitCode: 0, stdout: '{}', stderr: '' } as any }
  })
  on('tool.call', () => ({ result: { text: 'edited' } }))
  const r: any = await $.tool.call({ tool: 'Edit', file_path: '/elsewhere/a.py', old_string: 'a', new_string: 'b' } as any)
  expect(r.deny).toBeUndefined()
  expect(ran).toEqual([])
})
