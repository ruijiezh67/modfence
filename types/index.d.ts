// The modfence mod's state contract (hooks/register.tsx).

// overlap: files another live conversation also changed; warn: what the last turn's change shows to look at, or ''
export type Place = { label: string; overlap: string[]; warn: string }

// What `plugin/cli.py question` prints: the crossing question an edit raises, or {} when none.
export type Question = { id?: string; ask: string; options: string[]; module: string; root: string }

declare module 'claude-code' {
  interface PluginState {
    modfence: { place: Shaped<Place | null> }  // shape 'place-3'
  }
}
