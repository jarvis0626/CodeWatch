# README walkthroughs

These GIFs are stored in the repository and displayed directly by GitHub Markdown.
No image-hosting account or external tracking endpoint is required.

- `work-flow.gif`: the running v1.0.0 dashboard receiving scripted planning,
  implementation, validation, and completion reports through the local producer API.
  A disposable TypeScript project is watched; `src/data.ts` is actually modified on disk.
  The final frame opens the implementation card to show files and an observed import.
  This is a controlled example, not a recording of an autonomous coding agent.
- `file-connections.gif`: searching the same sample project for `src/app.ts`,
  opening its file details, and showing the actual local import of `src/data.ts`
  in the connection diagram.
- `reporting-modes.gif`: the running integration panel switching between Light and
  Detailed, saving the choice in the backend. It captures only the explanation
  panel, keeping generated machine-specific configuration out of the recording.

These walkthroughs were refreshed on 2026-10-15 from v1.0.0 using
`scripts/capture-readme.cjs`. They use headless Chrome and Playwright.
GIFs assemble actual UI screenshots with two-second holds; they are not
continuous screen recordings. No UI state or feature was drawn into the images.
The mode frames are padded to a common height. FFmpeg creates the GIF palettes
and encodes the animations. No generative images are used.
The capture uses a disposable example project and exposes no credentials or pairing links.

Static alternatives: [work flow](../codewatch-work-flow.png),
[compact companion](../codewatch-companion.png), and [phone view](../codewatch-phone.png).

To refresh, install the normal source dependencies and FFmpeg, build the frontend,
then run:

```powershell
npm.cmd --prefix frontend run build
node scripts/capture-readme.cjs
```

The script starts its own local backend on a free port, creates a temporary
project under `.local/`, submits the example reports, saves a real file change,
captures the three walkthroughs, and closes its own browser/backend. Scratch
frames stay under `.local/` for review; they are not committed. No personal
project or active desktop session is used. Keep examples labelled and avoid
capturing real source code, command output, tokens, or private paths.
