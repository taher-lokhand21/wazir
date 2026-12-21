# Which computer to use

The agent is light because the AI runs somewhere else. On an M1 MacBook Air the whole thing uses about 700 MB of memory. What matters is that the computer stays on.

## Macs

| Mac | Works? | Notes |
|---|---|---|
| Any Apple silicon Mac (M1 or newer) | **Yes** | Best choice. 8 GB is enough. A MacBook with a cracked screen is perfect |
| Intel Mac with macOS 13 or newer | Should | Our automated tests run on one, but nobody has reported using it day to day. Use a Claude plan or OpenRouter |
| Intel Mac stuck on macOS 12 or older | No | Claude Code needs macOS 13 |

Roughly, macOS 13 runs on MacBook Pros and iMacs from 2017, and MacBook Airs and Mac minis from 2018. Check in the Apple menu, under About This Mac. Intel Macs stop at macOS 26, which is fine for this.

To run the model on the Mac itself, memory is what counts: an 8 GB Mac can, slowly. See [which model fits](local.md#which-model-fits). Ollama only uses the processor on Intel Macs, so expect it to be too slow there.

## Setting up the spare Mac

- **Keep it plugged in** and somewhere with air around it. The lid can be shut: `./kit awake` sees to that.
- **Give it its own macOS user** if other people use the Mac.
- **Restarts:** the agent starts when you log in. With FileVault on, someone has to type the password after a power cut.
- **Reach it from your phone or main computer,** for when a website wants you to log in: [how](main-computer.md).

You can use your everyday Mac too. The agent sleeps when the Mac does.

## Windows

Not yet. The pieces exist: Claude Code runs on Windows 10 (1809) and newer, and the [WhatsApp bridge](https://github.com/taher-lokhand21/whatsapp-mcp/releases) has a Windows download. What's missing is an installer, a background service, and Windows versions of the steps that manage processes and passwords. If you'd like to build it, `agent/setup.py` is the file to start with, and we'd love the pull request.

## Linux and Raspberry Pi

Also not yet, and closer. The core runs on Linux and our tests check that on every change. It needs a systemd version of the background jobs in `agent/setup.py`. The bridge has Linux downloads for Intel/AMD and ARM.

## A cloud server

It would work in principle, but a home computer has two advantages. Websites treat it as a normal visitor, and your messages sit on a machine you own.
