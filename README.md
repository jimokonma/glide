<p align="center"><img src="logo.png" width="112" alt="Glide logo"></p>
<h1 align="center">Glide</h1>
<p align="center">Talk to your computer and it does the work.<br>Free and open source, for Windows, Mac and Linux. By <a href="https://www.jim-okonma.xyz/">Jim Okonma</a>.</p>
<p align="center">
<a href="#install-on-windows">Install on Windows</a> |
<a href="#install-on-mac">Install on Mac</a> |
<a href="#install-on-linux">Install on Linux</a> |
<a href="#if-something-goes-wrong">Help</a>
</p>

Say "open YouTube and play the latest Burna Boy video in full screen", and Glide moves the mouse, presses the keys and gets it done. It can open apps, search the web, fill in forms, sort files, play a movie from your disk and play a full game of chess. You can speak, type, or send a message from your phone.

You bring your own AI key. Glide works with Claude, OpenAI, Gemini, Grok, OpenRouter, or any service that is OpenAI compatible, including a model running on your own machine.

## What has been tested

| System | Status |
|---|---|
| Windows | Works. This is where Glide was built and is used, with Claude. |
| Linux | Tested on a small X11 desktop. Wayland is not supported. |
| Mac | **New, and not yet run on a Mac.** The code is written and the steps below are complete, but expect rough edges. |

The connections to OpenAI, Gemini, Grok and OpenRouter have been tested against a stand-in, not the live services. If you try Glide on a Mac, on another Linux system, or with one of those companies, please [open an issue](https://github.com/jimokonma/glide/issues) and say how it went.

## Before you start

You need:

1. A computer with a microphone, about 2 GB of free disk space and an internet connection. (No microphone? You can still type, but the setup test will report that the microphone failed.)
2. **Python 3.12.** Newer versions such as 3.14 are too new for some of the packages.
3. An API key from one of these companies. A normal chat subscription is not the same thing as an API key, and most companies bill the two separately.

| Company | Where to get a key |
|---|---|
| Claude | https://console.anthropic.com |
| OpenAI | https://platform.openai.com/api-keys |
| Gemini | https://aistudio.google.com/apikey |
| Grok | https://console.x.ai |
| OpenRouter | https://openrouter.ai/keys |

The first start takes about 15 minutes, because it installs the packages, downloads a speech model (about 500 MB) and tests every part. After that Glide opens straight away.

## Install on Windows

For Windows 10 and 11.

1. **Install Python 3.12.** Open the [Python 3.12.10 page](https://www.python.org/downloads/release/python-31210/), scroll to Files, and download **Windows installer (64-bit)**. Run it and keep the default choices. (3.12.10 is the version to pick: later 3.12 releases have no installer.)

   If you prefer the command line: `winget install Python.Python.3.12`

2. **Download Glide.** At the top of this page click the green **Code** button, then **Download ZIP**. Right-click the ZIP, choose **Extract All**, and put the folder somewhere permanent, for example `C:\Glide`. Do not run it from inside the ZIP.

   Or, with Git: `git clone https://github.com/jimokonma/glide.git C:\Glide`

3. **Start it.** Open the folder and double-click `start.bat`. If Windows shows a blue "Windows protected your PC" box, click **More info**, then **Run anyway**.

4. **Wait for the setup to finish.** A black window shows the progress. When it is done, Glide opens and a Glide shortcut appears on your Desktop. Use that shortcut from now on.

5. Continue with [Add your key](#add-your-key).

To control apps that run as administrator, such as Task Manager, right-click `start.bat` and choose **Run as administrator**.

## Install on Mac

Please read [What has been tested](#what-has-been-tested) first: the Mac version is new.

1. **Install Python 3.12.** Open the [Python 3.12.10 page](https://www.python.org/downloads/release/python-31210/), download the **macOS 64-bit universal2 installer** and run it. It works on both Apple silicon and Intel. Use this one and not the Homebrew version, which leaves out a part that Glide needs for its window.

2. **Download Glide.** Open the **Terminal** app (press Command+Space, type `Terminal`, press Return), then paste this and press Return:

   ```bash
   git clone https://github.com/jimokonma/glide.git ~/Glide
   ```

   If your Mac offers to install the command line developer tools, accept, wait for it to finish, and paste the line again.

3. **Start the setup:**

   ```bash
   cd ~/Glide && bash start.sh
   ```

4. **Give the permissions.** macOS does not let any app see the screen or move the mouse until you allow it. Open **System Settings**, then **Privacy & Security**, and switch **Terminal** on in each of these:

   - Accessibility
   - Input Monitoring
   - Screen Recording (on newer versions: Screen & System Audio Recording)
   - Microphone

   The first setup will probably stop at the screen or microphone test, because the permission was missing. That is expected. Close Terminal completely with Command+Q, open it again, and run the line from step 3 once more. It picks up from where it stopped.

5. Continue with [Add your key](#add-your-key).

From then on you can also double-click `start.command` in the Glide folder. If you downloaded the ZIP instead of using Terminal, macOS blocks that file the first time: try to open it once, then go to **System Settings**, **Privacy & Security**, scroll down and click **Open Anyway**.

## Install on Linux

1. **Check that you are on X11.** Run:

   ```bash
   echo $XDG_SESSION_TYPE
   ```

   It must say `x11`. If it says `wayland`, log out and look for an Xorg or X11 session on the login screen. Newer GNOME releases no longer have one (Ubuntu dropped it from version 25.10), so there you need a desktop that still offers X11, such as Xfce. Wayland does not let a program see the screen or move the mouse the way Glide needs.

2. **Install the system packages.** On Ubuntu, Debian and Mint:

   ```bash
   sudo apt update
   sudo apt install git python3-venv python3-tk python3-gi gir1.2-atspi-2.0 libportaudio2 espeak-ng xclip
   ```

   On Fedora (not tested yet):

   ```bash
   sudo dnf install git python3-tkinter python3-gobject at-spi2-core portaudio espeak-ng xclip
   ```

   Glide needs Python 3.10 to 3.13. Check yours with `python3 --version`. If it is newer than that, install Python 3.12 with its `venv` and `tkinter` parts next to it: `start.sh` looks for `python3.12` first.

3. **Download and start Glide:**

   ```bash
   git clone https://github.com/jimokonma/glide.git ~/glide
   cd ~/glide
   bash start.sh
   ```

4. Glide also adds itself to your app menu, so you can open it from there next time.

5. Continue with [Add your key](#add-your-key).

## Add your key

1. Glide opens its **Settings** window the first time. Paste your API key. For most companies it recognises which one it is.
2. Press **Check key**, then **Save**.
3. If you like, tell Glide a little about yourself: your city, your work, the airlines and shops you prefer. It uses that to choose better and ask you less.

You can change the company, the models and the key at any time: click the Glide logo, then **Settings**. The model you choose must be able to see pictures and use tools.

Next, Glide asks you to read six short sentences so that it learns your voice. After that it ignores other people, videos and calls.

## Your first command

1. Press **Ctrl+Alt+G** (on a Mac, Control+Option+G), or tap the microphone icon.
2. Say: "Open YouTube and search for jazz piano."
3. Pause. Glide starts by itself when you stop talking.

It keeps listening, so just say the next thing. More to try:

- "Turn the volume down to 30"
- "Find the movie Gladiator on my computer and play it"
- "Open my Downloads folder and sort it by date"
- "Find me the cheapest flight from Lagos to Abuja on Friday" (it finds a site, does the search, and asks before booking)
- "Open lichess, start a game against the computer at level 5 and win"

| To do this | Do this |
|---|---|
| Start or stop listening | Ctrl+Alt+G, the microphone icon, or say "stop listening" |
| Stop the current job | Ctrl+Alt+X, say "stop", or push the mouse into the top-left corner of the screen |
| Interrupt while it is speaking | Start talking |
| Type a command | Click the box in the Glide bar, type, press Enter |
| Open the menu | Click the logo |
| Close Glide | The X on the bar |

A blue glow around the screen means Glide is active. You can give it several jobs: those that do not depend on each other run at the same time, up to three.

## Control it from your phone (optional)

1. In Telegram, open @BotFather, send `/newbot`, follow the steps and copy the token.
2. Open the `.env` file in the Glide folder with a text editor, add `TELEGRAM_BOT_TOKEN=your-token`, and restart Glide.
3. Send any message to your new bot. It replies with your user id.
4. Add `TELEGRAM_ALLOWED_USER_ID=your-id` to `.env` and restart again. Now only you can control it.

Then send it a text or a voice note. `/screen` sends you a screenshot and `/stop` stops the job.

`.env` appears after you save your key. Its name starts with a dot, so your system may hide it: press Command+Shift+. in Finder, or Ctrl+H in most Linux file managers.

## Chess

Chess works straight away with a small built-in engine. The first time you ask for a game, Glide offers to download Stockfish from its official page (about 100 MB, once), which is far stronger. Stockfish is a separate program under the GPL licence and is not part of this repository.

**Play fair.** Using an engine in games against people on chess.com or lichess breaks their rules, and they close accounts for it. Play against the computer, or against friends who know.

## What it costs to run

Glide is free. You pay your AI company for what you use. To keep that small:

- Common commands such as "open Spotify" run with no AI call.
- Glide reads buttons and text straight from the system, and takes a screenshot only when it has to.
- A quick, low cost model works first, and calls the smart one only when it is stuck.
- Your speech is turned into text on your own computer.

Every job writes what it used to `usage.log`. The amounts are worked out from Claude list prices, so the usage page of your AI company has the final word. For other companies the log shows tokens only.

## Safety and privacy

Glide can control your whole computer, so please read this part.

- It asks before it deletes files, sends messages as you, installs software, places orders or shuts down. It stops at the payment page: you type card details and press pay yourself. It never types passwords.
- When a site asks you to log in or prove you are human, it waits for you and carries on when you are done.
- What you say (as text), what you wrote about yourself, and pictures of your screen when needed are sent to the AI company you chose. Do not leave banking or private chats open while it works.
- Your key is stored in `.env` in the Glide folder as plain text. Never share that file or put it on GitHub.
- Your voice profile is a set of numbers, not a recording, and stays on your computer. It is a filter, not a lock: a good recording of you could pass. Switch the microphone off when you are not using Glide.
- Text on web pages and in documents is meant to be treated as information, never as orders. No AI follows that perfectly, so keep an eye on it.

## If something goes wrong

Look in `check.log` first. It lists every part Glide tested, with OK or FAIL next to it, and never contains your key.

| What you see | What to do |
|---|---|
| "Could not find Python 3.12" (Windows) | Install [Python 3.12.10](https://www.python.org/downloads/release/python-31210/), then run `start.bat` again. |
| "Installing the packages failed" | Usually the internet connection or the wrong Python version. Details are in `setup.log`. |
| FAIL next to Microphone | Plug in a microphone and allow it. On Windows: Settings, Privacy & security, Microphone, and let desktop apps use it. |
| FAIL next to an AI model | The key is wrong, or the account has no credit. |
| It ignores your voice | Click the logo and choose **Learn my voice again**, or set `GLIDE_VOICE_CHECK=false` in `.env`. |
| It misunderstands your accent | Set `GLIDE_WHISPER_MODEL=medium.en` in `.env`. It is slower without a graphics card. |
| Nothing happens on a Mac | Check all four permissions, then quit Terminal with Command+Q and start again. |
| It cannot click or see on Linux | You are probably on Wayland. See step 1 of the Linux guide. |

Still stuck? [Open an issue](https://github.com/jimokonma/glide/issues) with your system, your Python version and the contents of `check.log`.

## Update or remove Glide

**Update:** if you used Git, close Glide, run `git pull` in the Glide folder and start it again. If you used the ZIP, download the new one and copy its files over the old ones. Your key and voice profile stay. If new packages were added, delete `ready.txt` inside `.venv312` (Windows) or `.venv` (Mac and Linux) so that the setup runs again.

**Remove:** close Glide and delete its folder and the Desktop shortcut. On Linux, also delete `~/.local/share/applications/glide.desktop`. The speech model is kept in the `.cache/huggingface` folder in your home folder, and you can delete that too if no other program uses it.

## More settings

The common ones are in the Settings window. The rest go in `.env`, and [`.env.example`](.env.example) lists them.

| Setting | What it does |
|---|---|
| `GLIDE_WHISPER_MODEL` | `base.en` is fastest, `small.en` is the default, `medium.en` is most accurate |
| `GLIDE_SMART_MODEL`, `GLIDE_FAST_MODEL` | Which models to use for hard and quick jobs |
| `GLIDE_EFFORT` | `low` is quickest. Try `medium` if it makes mistakes on hard jobs |
| `GLIDE_SAVER` | `false` makes the smart model do everything, which costs more |
| `GLIDE_SPEAK_REPLIES` | `false` stops it talking back |
| `GLIDE_TALK_HOTKEY`, `GLIDE_STOP_HOTKEY` | Change the shortcuts |
| `GLIDE_NAIRA` | Naira to the dollar in `usage.log`. `0` hides it |

## How it works

1. You give a command. Very common ones run at once, with no AI.
2. Everything else goes to the AI you chose, with a list of things Glide can do: open, click, type, read a window, take a screenshot, run a command, ask you.
3. The AI picks one, Glide does it and reports back. This repeats until the job is finished.

Because it works in steps, simple jobs take a few seconds and longer ones take tens of seconds. Turn-based games are fine. Fast action games are beyond it.

| File | What it holds |
|---|---|
| `main.py` | Starts everything and routes commands |
| `check.py` | Tests every part without clicking or typing |
| `glide/agent.py` | The loop with the AI and its instructions |
| `glide/brains.py`, `glide/claude.py` | The connection to each AI company |
| `glide/tools.py` | Every action Glide can take |
| `glide/win.py`, `glide/mac.py`, `glide/linux.py` | Everything that differs per system |
| `glide/voice.py`, `glide/voiceprint.py`, `glide/speak.py` | Listening, knowing your voice, speaking |
| `glide/overlay.py`, `glide/glow.py`, `glide/settings.py` | The bar, the glow and the Settings window |
| `glide/chess_tool.py`, `glide/chess_eyes.py` | Chess |

## Help build it

Testers on Mac and Linux are the most useful right now. Open an issue with what worked and what did not. To change the code: fork the repository, make a branch, and send a pull request that says what you changed and which system you tried it on.

## Licence

[MIT](LICENSE), by Jim Okonma. Use it, change it and build on it, and keep the licence file with your copy.

Glide is an independent project. It is not made or endorsed by Anthropic, OpenAI, Google or xAI.
