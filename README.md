# AMBERWRITE
A terminal writing studio with warm amber/brown menus, a black writing area, and live paragraph alignment.

## Install on Ubuntu
Requires Python 3.11 or newer. From a copy or clone of this repository, open a terminal in the project directory.

Install system prerequisites if they are missing:

```bash
sudo apt update
sudo apt install python3 python3-venv python3-pip aspell aspell-en git
```

Create an isolated Python environment, install AMBERWRITE, and launch it:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/amberwrite
```

The `-e` installation uses this checkout directly: source changes take effect on the next launch. No activation or system-wide Python installation is needed. Alternatively, run `./run` from the checkout. To make `amberwrite` available in the current shell, activate the environment with `source .venv/bin/activate`.

Install the desktop-menu entry and amber book icon:

```bash
python3 install-launcher.py
```

Search for **AMBERWRITE** in the application menu, then pin it to your dock using your desktop's favorite/pin action. Re-run the installer if you move the checkout. The launcher uses this checkout's `.venv`, so keep the project directory in place.

Jan is optional: the writing app, book management, exports, and local spelling work without it. Initial Python dependency installation needs internet; ordinary writing does not.

## Run
On the original installation, run `amberwrite`, `~/.local/bin/amberwrite` or `~/amberbook/run`. On a fresh checkout use `.venv/bin/amberwrite`, `./run`, or the desktop launcher. The old `amberbook` command remains a compatibility alias.

The default book is `~/Documents/Amberbook/my-book.amber.json`. Pass another path to open or create a different book, for example `amberbook ~/Documents/my-novel.amber.json`.

## Application launcher
Search for **AMBERWRITE** in your application launcher. Its amber book icon opens the app in your default terminal. The desktop entry keeps its original identifier, preserving existing dock pins.

To reinstall the launcher after moving this project, run `python3 install-launcher.py` from the project directory. The app's virtual environment must already be installed.

## Writing
The left sidebar organizes chapters; writing fills the entire right side. On narrow terminals the sidebar starts hidden; F6 toggles it.

## Menus, pages and live alignment
Click **File, Edit, Format, Chapters, View, Tools or Help**, or press **F10**. Use Left/Right to switch menus, Up/Down to choose, Enter to activate and Escape to return to writing. Alt+F/E/O/C/V/T/H opens the corresponding menu. Menus restore your cursor and selection.

**F11** toggles the page outline versus an edge-to-edge writing canvas. This preference is remembered in `~/.config/amberwrite/display.json` (or under `XDG_CONFIG_HOME`).

**View → Book width…** sets a centered text column inside the full writing frame. Choose **5 × 8**, **5.5 × 8.5**, **6 × 9** (default), **7 × 10**, **8.5 × 11** inches, or **Full width**. The presets use 42, 48, 54, 66 and 84 text columns respectively: approximate book text blocks with 0.75-inch side margins at 12 terminal columns per inch. Narrow terminals automatically use the available width.

The selected width is remembered, applies to live alignment and preview, and remains active with the page outline hidden. It is a writing guide, not an exact physical page size; it does not change manuscript text or HTML/print dimensions. Select Full width to wrap across the entire frame.

Use **Format → Align left / Align center / Align right / Justify**, or **Ctrl+L / Ctrl+R / Alt+R / Alt+J**. Alignment changes immediately while you type, without tags or padding spaces in your document. Enter starts a paragraph; new paragraphs inherit alignment. Select multiple paragraphs to format them together. Undo/redo restores both text and alignment.

Justification stretches word spacing on wrapped rows, leaving the final row of each paragraph unstretched. Mouse selection and cursor navigation follow the visible aligned text. Inline bold/italic/underline still use the existing markup-and-preview model.

## Keyboard shortcuts

- **Ctrl+J:** add chapter. **F3:** rename. **F4:** delete with confirmation.
- **Alt+Up / Alt+Down:** reorder the current chapter.
- **F2:** set book title and author.
- **Ctrl+B / Ctrl+I / Ctrl+U:** wrap selected text in bold, italic, or underline markers. With no selection, insert markers and type between them. Alt+I also works for italic on terminals that treat Ctrl+I as Tab.
- **F5:** switch between editing and a styled preview.
- **Ctrl+Z / Ctrl+Y:** undo / redo in the editor.
- **F7:** offline US English spelling check. Select an error, edit the replacement if needed, then choose Replace all or Ignore word. Press F7 again for remaining errors.
- **F8 / F9:** dictionary / thesaurus. Select or enter one word.
- **Ctrl+S:** save. Autosave also runs every three seconds.
- **Ctrl+N / Ctrl+O:** new / open book by file path.
- **Ctrl+E:** export Markdown and printable HTML beside the book.
- **Ctrl+Q:** save and quit. A failed save leaves the app open.
- **F1:** full keyboard guide. **Escape:** close a dialog.

Mouse selection and menus also work. Some terminals intercept shortcuts; the menu bar and footer provide clickable actions.

## Formatting and pages
Bold uses `**text**`, italic uses `*text*`, and underline uses `==text==`. Markers remain visible while editing; F5 previews their appearance. Underline contents are treated as literal text, so apply bold or italic outside the underline markers to combine styles, such as `**==important==**`.

The page outline is visual, not exact print pagination. HTML export preserves paragraph alignment and inline styles, and starts each chapter on a new printed page; open it in a browser and print to PDF. Plain Markdown export keeps your prose and inline markup, but cannot preserve paragraph alignment. Other Markdown readers may show the custom underline markers.

## Storage and privacy
Books are readable UTF-8 JSON. Version-1 Amberbook files load normally with left alignment; new saves use version 2 with alignment stored separately from prose. Old pre-AMBERWRITE app versions cannot read version-2 books. Saves use an atomic replacement; `.bak` contains the previous valid save. If a book is damaged, AMBERWRITE attempts to load the backup and warns you. Recovery is the previous saved revision, not necessarily your latest keystrokes. Maintain separate backups for valuable manuscripts.

Only one instance is allowed at a time, including through the old `amberbook` alias. The default manuscript path and process lock remain unchanged. Export never silently overwrites an existing export; choose a new base path when asked.

Spelling uses the local `aspell` program and needs no internet. Dictionary and thesaurus require internet and send only the word you explicitly request to Free Dictionary API (`dictionaryapi.dev`) or Datamuse (`api.datamuse.com`). No chapter contents are uploaded. Requests have timeouts; service availability and vocabulary may vary.

## Jan writing companion
Press **F12** to open or close chat on the right, or choose **View → Writing companion**. On narrow terminals chat temporarily occupies the workspace; Escape returns to writing. The panel is warm amber/brown; only the manuscript writing area has a black backdrop.

### Start Jan
1. Install and open [Jan Desktop](https://www.jan.ai/). AMBERWRITE connects to Jan but does not install, start, stop or reconfigure Jan itself.
2. In Jan, download or import a **local** model. An existing GGUF can be imported without another download. If installed during earlier setup, the Google model is at `~/.local/share/amberwrite/ai/gemma-4-E2B_q4_0-it.gguf`. Choose a smaller compatible model if responses are slow.
3. In **Settings → Local API Server**, select the local default model and **Start Server**. Keep the host at `127.0.0.1`; the default base URL is `http://127.0.0.1:1337/v1`.
4. Leave Jan's **Execute Tools on Server** off for this connection. AMBERWRITE handles optional web search itself and does not run model-generated tool calls.
5. In AMBERWRITE press **F12 → Settings → Refresh models**, select your local model and **Save**. The address/model are remembered in `~/.config/amberwrite/jan.json` (or under `XDG_CONFIG_HOME`).

No paid cloud account or cloud API key is required for local models. If you explicitly configured a password on Jan's local server, supply it through `AMBERWRITE_JAN_API_KEY` in the environment used to launch AMBERWRITE. It is never stored in the app's settings or shown in the UI. The desktop launcher must inherit that environment too.

Only loopback server URLs are allowed. Requests ignore HTTP proxy environment variables and do not follow redirects. **Jan can route models to configured cloud providers**, so select a local model in Jan to keep inference on your computer; a loopback address alone cannot guarantee the model behind Jan is local.

### Chat and manuscript control
- Type a question and press **Enter**, or click **Send**. Replies stream while you continue writing.
- **Stop** closes this request; Jan remains running and controls whether any already-started inference stops immediately.
- **Attach selection** explicitly includes highlighted manuscript text, with a visible attachment preview. Attachments are capped at 3,000 characters. **Remove** removes the pending attachment; **Clear** also forgets previous chat context.
- **Insert answer** explicitly inserts a completed answer at the writing cursor, without replacing selected prose. Undo it with **Ctrl+Z**. Return to the answer's original chapter before inserting it.
- Follow-up context is bounded to recent conversation. Long histories are omitted with a notice, and a small-context model may still require shorter questions.
- Chat is session-only and is not saved into the book. Opening another book clears chat/attachments and cancels the active request.

### Optional web access
**Web search (online)** is off by default. When checked, AMBERWRITE sends **only the current question** to Exa's public, keyless search endpoint, then supplies bounded search references to Jan. Source links appear in the conversation. Attached manuscript text and previous chat history are not added to the search request; anything you type directly in the question is part of that query.

This is AMBERWRITE-managed research, not an assumption that Jan Desktop's built-in web tools are available through its API. Search can be unavailable or rate-limited; an error stops the request rather than presenting offline guesses as fresh research. Uncheck it to chat without internet. References are untrusted text; AMBERWRITE does not execute commands/tools or automatically open result URLs.

AMBERWRITE keeps chat in memory, but **Jan may log requests and responses** according to its own settings. Review Jan's logging and provider settings for sensitive writing.

The earlier `setup-companion.py` direct-runtime installer is not needed for Jan integration; its existing model files can remain for import. Nothing launches that runtime in this mode.

### Jan troubleshooting and verification
- **Cannot connect:** confirm Jan reports its Local API Server as running. Compare the address and API prefix in Jan with the URL under AMBERWRITE's companion Settings. The default is `http://127.0.0.1:1337/v1`.
- **No models:** import/download a local model in Jan and select it as the default, then click Refresh models in AMBERWRITE. Select an actual discovered model ID rather than guessing one.
- **Authentication failed:** either disable authentication on the loopback-only Jan server, or supply your configured local-server password through `AMBERWRITE_JAN_API_KEY` before launching AMBERWRITE. Do not put it in the README, Git, or `jan.json`.
- **Slow or timed-out answers:** use a smaller local model, reduce the amount of attached text, and check Jan's server timeout. AMBERWRITE requests at most 512 output tokens per reply.
- **Web search unavailable:** uncheck Web search and retry. Search uses an external, keyless service with variable limits; offline chat does not require search to work.
- To verify setup, ask a short writing question with Web search off. Then enable Web search and ask a public research question. Confirm that source links appear and that no manuscript text is inserted until you choose Insert answer.

Automated tests use a Jan-compatible loopback test server, not a bundled Jan installation. A passing test suite does not mean Jan is running or that a particular local model is available.

## Future updates
Save your work and quit AMBERWRITE before updating. Keep separate backups of valuable books; Git tracks the app, not manuscripts, model downloads, or personal settings.

If you use a remote Git repository and the checkout has no uncommitted changes, obtain updates with `git pull --ff-only`. No remote is configured automatically; check with `git remote -v`. If there is no remote, apply your local code changes or copy in the updated source instead. Do not discard uncommitted changes to force an update.

From the project directory, refresh the editable installation and reopen the app:

```bash
.venv/bin/python -m pip install -e .
python3 install-launcher.py
.venv/bin/amberwrite
```

Reinstalling is important when dependencies or command entry points change. Reinstall the launcher when its icon, name, or project location changes. Existing books in `~/Documents/Amberbook` and settings under `~/.config/amberwrite` remain separate from the application code.

For development updates, install the test tools and validate before committing:

```bash
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/python -m pytest
.venv/bin/ruff check .
.venv/bin/ruff format --check .
```

Then review `git status` and `git diff`, stage only the intended files, and commit them. Configure your own Git author name/email before making future commits; the initial commit may use Warp's author identity when no user identity is configured.

## Development
Requires Python 3.11+ on Linux, and Aspell with English dictionaries.

The app uses a private `.venv`. To recreate it, use `python3 -m venv .venv`, then `.venv/bin/python -m pip install -e '.[dev]'` from this directory.

Run `.venv/bin/python -m pytest` for tests and `.venv/bin/ruff check .` for lint checks.
