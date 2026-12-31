# CodeWatch v1.1

**See what your AI coding assistant is working on, without scrolling through its chat.**

CodeWatch is a Windows app that stays beside your editor. It shows the current task, the steps your assistant has reported, and the files being changed. You can send it the next prompt from the same window, keep a small view on top of your work, or check progress from your phone.

## Download for Windows

Choose **one** option. The installer and portable EXE contain the same app, version **1.1.0**, for Windows x64. Sending prompts from the app is new in this version.

| Download | Which one should I choose? |
| --- | --- |
| **[Install CodeWatch](https://github.com/jarvis0626/CodeWatch/releases/download/v1.1.0/CodeWatch-v1.1.0-x64-setup.exe)** | **Recommended.** Run the setup wizard, then open CodeWatch from your Start menu. Uninstall it later through Windows Settings > Apps. |
| **[Portable CodeWatch](https://github.com/jarvis0626/CodeWatch/releases/download/v1.1.0/CodeWatch-v1.1.0-x64-portable.exe)** | Keep the EXE in a folder and double-click it. No setup wizard is needed. The app creates its runtime files automatically when opened. |
| **[Both downloads in one ZIP](https://github.com/jarvis0626/CodeWatch/releases/download/v1.1.0/CodeWatch-v1.1.0-Windows-x64.zip)** | Includes the installer, portable EXE, a short getting-started guide, and file checksums. Extract the ZIP, then choose one EXE. |

No Python, Node, Docker, or model API key is needed to run CodeWatch. The Windows builds are unsigned, so Windows may show a security prompt. Quit any older CodeWatch instance from its tray menu before opening a new version; there is no automatic updater.

[All 1.1.0 downloads](https://github.com/jarvis0626/CodeWatch/releases/tag/v1.1.0) | [Verify a download](https://github.com/jarvis0626/CodeWatch/releases/download/v1.1.0/SHA256SUMS.txt) | [Run from source](docs/technical-reference.md#start-locally)

## Get started in a few minutes

1. **Open CodeWatch.** Use the installer above, or double-click the portable EXE. A short first-run guide explains the controls; finishing or skipping it saves your choice.
2. **Choose your project folder.** Keep working in your usual editor. Supported files you create, edit, or delete appear automatically.
3. **Connect your coding assistant.** Open **Connect your AI** and copy the generated configuration into your coding tool's MCP settings. MCP is the connection that lets the assistant send progress updates to CodeWatch. Use the paths shown by **your own app**, not somebody else's screenshot. [Connection instructions](docs/integrations.md)
4. **Start a task.** Tell your coding assistant: **"Use CodeWatch while working on this project."** Its reports become connected steps you can click to inspect.
5. **Keep the view where you need it.** Choose **Always on top** for the small companion, or turn on **Phone view** and scan its QR code.

You need a coding tool that supports MCP for task descriptions and completion reports. You can watch file changes without connecting an assistant. To look around first, open the app's **Demo** tab for a labelled example.

## Follow the work, step by step

See what your assistant says it is doing now and which steps it has finished. Click a step to see its files, saved changes, reported checks, and known file connections. Click the same step again to close its details.

![A sample task moving from planning through implementation and checking to completion, then opening a step's file details](docs/media/work-flow.gif)

*Captured from the running app using a sample project, scripted example reports, and real file saves. This is a walkthrough, not an autonomous agent building an application.*

## Send your AI the next prompt

Type into **Prompt your AI** and press Enter. Your prompt travels through the same MCP connection your assistant already uses, and its answer appears underneath.

<img src="docs/codewatch-prompts.png" alt="A prompt sent from CodeWatch with the assistant's answer below it" width="720">

- **While your assistant is working**, the prompt arrives with its next CodeWatch update. You can cancel it until then.
- **When it finishes**, it keeps listening for new prompts for the time you choose (10 minutes by default) and starts on yours right away.
- **When nothing is listening**, the box says so. MCP cannot wake an assistant that has stopped, so choose **Copy start message** and paste it into your assistant's chat once.

Listening uses a little of your assistant's allowance, because it has to ask again every so often. Set **Keep listening for** to **Off** to avoid that. [How prompts are delivered](docs/integrations.md#send-prompts-from-codewatch)

## Keep a small view beside your editor

**Always on top** opens the compact companion. It keeps the work flow, latest report, and working file in view while you use another window. Choose **Open full app** to return to the complete dashboard.

<img src="docs/codewatch-companion.png" alt="CodeWatch's compact companion with connected steps and the current file" width="440">

## See which files connect

The **Project map** groups your project into folders. Search for a file, open its connections, and see which local files it uses or which files use it. Turn on the connection diagram when you want a flowchart for the selected file.

![Opening a sample file in the project map and showing its import connections as a diagram](docs/media/file-connections.gif)

*Connections come from supported local imports or explicit assistant reports. They help explain the code; they are not a recording of the running program.*

## Choose simple or detailed updates

Open **Connect your AI** and choose a reporting mode:

- **Light:** key milestones, important blockers, and the final result. This is the default.
- **Detailed:** more steps, command and test reports, and reported file relationships.

![Switching between Light and Detailed reporting in the running app](docs/media/reporting-modes.gif)

The app remembers your choice. Your assistant receives the selected guidance on its next CodeWatch tool call. File watching and completion alerts are available in both modes. Light asks for fewer reports; it does not guarantee a particular reduction in model usage.

## Check progress from your phone

Turn on **Phone view**, scan the QR code, and open the private pairing link. You can follow progress from another Wi-Fi network or mobile data, even away from the computer. The phone view is read-only: it cannot run commands or send another prompt to your assistant.

<img src="docs/codewatch-phone.png" alt="The phone view showing work steps and completion alert controls" width="320">

Keep the PC awake, online, and running CodeWatch with sharing active. A sharing link expires after eight hours; stopping sharing, quitting the app, or switching projects also ends it. A new sharing link needs new phone pairing and notification setup.

## Get a notification when work is reported complete

Fresh completion reports show a notice inside CodeWatch and a Windows notification. Clicking the Windows notification opens the full app.

For phone notifications, tap **Enable completion alerts** in the paired phone view and allow notifications. Supported browsers can deliver these alerts with the view closed or the screen locked. On iPhone/iPad, add the view to your Home Screen, open that installed view, pair it if prompted, then enable alerts there. Browser permissions and phone settings affect delivery; the PC and sharing session must stay online. [Phone setup and troubleshooting](docs/phone-view.md)

**"Work reported complete" means your assistant reported that it finished.** It does not certify that every test passed. Tests and commands reported by the assistant are labelled separately from results captured through CodeWatch's command wrapper.

## What CodeWatch does with your project

CodeWatch watches supported files in the local folder you choose. It does not execute your project just because you select it. Prompts you type go only to the assistant connected on this computer; they are never shown in the phone view. File observation and the dashboard do not call an AI model; progress reports use your existing coding assistant.

CodeWatch does not read your assistant's private reasoning or automatically turn every chat message into a step. Task explanations and completion depend on the assistant sending reports. CodeWatch saves your sessions on this computer, so you can reopen them under **Earlier sessions** after closing the app. A saved session holds your prompts, the answers, events, and reported commands with their output, which can include anything a command printed. It never holds file contents. The newest 50 are kept. You can delete them there, or turn saving off. The app currently watches one local project at a time; remote/cloud workspace observation and native IDE interception are not included.

## Help and developer information

| Guide | What it covers |
| --- | --- |
| [Connect your assistant](docs/integrations.md) | MCP setup, Light/Detailed reporting, and connection troubleshooting. |
| [Work flow](docs/work-flow.md) | Step cards, file changes, results, and the compact companion. |
| [Project map](docs/project-map.md) | Folders, imports, and file connections. |
| [Phone view](docs/phone-view.md) | Pairing, background alerts, expiration, and network requirements. |
| [Windows packages](docs/windows-packaging.md) | Building the installer, portable EXE, and combined ZIP. |
| [Technical reference](docs/technical-reference.md) | Source setup on Windows, macOS, and Linux; API, scanner coverage, and test commands. |
| [README recordings](docs/media/README.md) | How the GIF walkthroughs were captured. |
