# AMBERWRITE
A terminal writing studio with warm amber/brown menus, a black writing area, and live paragraph alignment.

## Amber CRT appearance
AMBERWRITE uses an amber-phosphor CRT-inspired palette: orange-amber prose, brighter amber headings and block cursor, dimmer amber hints, and near-black warm panels. The writing area stays true black; menus, chapter navigation, dialogs and AI chat keep subtle warm backgrounds.

Dropdowns, checkboxes, scrollbars and notifications use the same amber theme rather than default blue accents. There is no artificial flicker, scanline overlay or blur over your writing.

The title strip uses a slightly lighter warm brown than the menu strip, so the book title and menu row are visually distinct. Live proofreading uses red only to flag possible writing mistakes.

Dedicated Kitty launches also receive an amber ANSI palette, opaque background, selection colors and a steady block cursor. Overrides apply only to AMBERWRITE's Kitty process, not your global Kitty configuration. Your saved font family and size are unchanged. Reopen AMBERWRITE from the launcher to apply the updated terminal colors.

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

AI backends are optional: the writing app, book management, exports, and local spelling work without them. Jan remains the default; Puter is an explicit cloud option. Initial Python dependency installation needs internet; ordinary writing does not.

## Run
On the original installation, run `amberwrite`, `~/.local/bin/amberwrite` or `~/amberbook/run`. On a fresh checkout use `.venv/bin/amberwrite`, `./run`, or the desktop launcher. The old `amberbook` command remains a compatibility alias.

The default book is `~/Documents/Amberbook/my-book.amber.json`. Pass another path to open or create a different book, for example `amberbook ~/Documents/my-novel.amber.json`.

## Application launcher
Search for **AMBERWRITE** in your application launcher. Its amber book icon opens the app in your chosen terminal (the system default unless Kitty is enabled below). The desktop entry keeps its original identifier, preserving existing dock pins.

To reinstall the launcher after moving this project, run `python3 install-launcher.py` from the project directory. The app's virtual environment must already be installed.

## Kitty whole-application font
This setting changes the font for the **entire AMBERWRITE terminal window**—editor, menus, chapters and companion—not the font stored in a book or used in an export.

Install Kitty if needed (it is optional and is not installed by AMBERWRITE):

```bash
sudo apt install kitty
```

In AMBERWRITE open **View → Terminal font…**, enter an installed monospaced font family and a size from **6 to 72 points**, and optionally check **Use Kitty for the AMBERWRITE desktop launcher**. The dialog shows installed monospace font suggestions when Fontconfig is available.

Save, quit and reopen using the desktop launcher with that checkbox enabled, or explicitly launch in Kitty:

```bash
amberwrite --kitty
```

You can also configure the font without opening the editor:

```bash
amberwrite --set-font "DejaVu Sans Mono" --font-size 14
amberwrite --kitty
```

`--set-font` and `--font-size` save the preference and enable Kitty for desktop launches. They exit without opening a book unless combined with `--kitty`. Use `.venv/bin/amberwrite` if the command is not on your PATH.

Settings are stored in `~/.config/amberwrite/terminal.json` (or under `XDG_CONFIG_HOME`):

```json
{
  "font_family": "DejaVu Sans Mono",
  "font_size": 14,
  "use_kitty": true
}
```

Font changes apply on the **next dedicated Kitty launch**, not live to an already-open window. Kitty may substitute another font if a family is missing. Bold and italic faces follow the chosen family automatically. This is still a fixed-cell terminal editor; it does not add per-selection document fonts or mixed font sizes.

AMBERWRITE passes overrides only to its own Kitty process, disables remote control, and does not edit `~/.config/kitty/kitty.conf` or change other terminal windows. Ordinary `amberwrite` still uses the current terminal. If Kitty is preferred but missing, the desktop launcher uses the system terminal and warns that the custom font was not applied; explicit `--kitty` reports an error instead.

Re-run `python3 install-launcher.py` after updating from an older release. The menu entry now uses `--desktop` to select Kitty or the default terminal at launch time, while keeping the same icon and desktop-entry ID.

## Writing
The left sidebar organizes chapters; writing fills the entire right side. On narrow terminals the sidebar starts hidden; F6 toggles it.

## Chapter subsections
Choose **Chapters → Add subsection…**, click **+ Subsection**, or press **Ctrl+Shift+J** to add a named writing section beneath the current chapter. Subsections appear indented in the sidebar and each has its own text, paragraph alignment, and inline formatting. Selecting the chapter still opens its original introductory text; adding subsections does not split or move existing prose.

Select a sidebar entry to edit it. **F3** renames the selected chapter/subsection, **Alt+Up/Down** reorders it among siblings, and **F4** deletes it after confirmation and a successful safety snapshot. Deleting a chapter also removes its subsections. The last chapter cannot be deleted, but its subsections can. Only one level of subsections is supported.

**Page Up/Down** continues to navigate top-level chapters. Whole-book word counts, search/replacement, Save As, snapshots/restoration, and exports include all subsection text. Searching from a chapter includes its subsections; searching from a subsection is local to that subsection unless Whole book is selected. Spelling checks and preview apply to the active writing entry.

Markdown exports subsection headings as `###`; HTML uses `<h3>` within the parent chapter, without an extra printed page break for each subsection.

Books containing subsections use **format version 4**. Before upgrading an existing file, AMBERWRITE preserves the original once in `<book-file>.pre-v4.bak`. **Do not open version-4 books in older AMBERWRITE releases**, which cannot preserve subsections. Existing version 1–3 books remain readable; books that have never used subsections can continue to save as version 3.

## Menus, pages and live alignment
Click **File, Edit, Format, Chapters, View, Tools or Help**, or press **F10**. Use Left/Right to switch menus, Up/Down to choose, Enter to activate and Escape to return to writing. Alt+F/E/O/C/V/T/H opens the corresponding menu. Menus restore your cursor and selection.

On terminals that report a standalone Alt press (including compatible Kitty keyboard-protocol terminals), tap **Alt** to reveal underlined access letters: **F**ile, **E**dit, F**o**rmat, **C**hapters, **V**iew, **T**ools and **H**elp. Then press the letter to open that menu, or press Alt again/Escape to cancel. Access letters are always underlined while a menu is open. Some terminals do not send Alt by itself; use **F10** to reveal the menu letters and navigate, or use the direct **Alt+letter** shortcuts. No terminal-wide settings are changed.

The shortcuts along the bottom are the **keyboard-help footer**, separate from the status bar and manuscript. They show available commands and can be clicked; function-key names stay uppercase (for example **F7**, **F10**, **F12**). Revealing menu access letters does not add extra Alt-key hints to this footer or insert text into your book.

**F11** toggles the page outline versus an edge-to-edge writing canvas. This preference is remembered in `~/.config/amberwrite/display.json` (or under `XDG_CONFIG_HOME`).

**View → Book width…** sets a centered text column inside the full writing frame. Choose **5 × 8**, **5.5 × 8.5**, **6 × 9** (default), **7 × 10**, **8.5 × 11** inches, or **Full width**. The presets use 42, 48, 54, 66 and 84 text columns respectively: approximate book text blocks with 0.75-inch side margins at 12 terminal columns per inch. Narrow terminals automatically use the available width.

The selected width is remembered, applies to live alignment and preview, and remains active with the page outline hidden. It is a writing guide, not an exact physical page size; it does not change manuscript text or HTML/print dimensions. Select Full width to wrap across the entire frame.

Use **Format → Align left / Align center / Align right / Justify**, or **Ctrl+L / Ctrl+R / Alt+R / Alt+J**. Alignment changes immediately while you type, without tags or padding spaces in your document. Enter starts a paragraph; new paragraphs inherit alignment. Select multiple paragraphs to format them together. Undo/redo restores both text and alignment.

Justification stretches word spacing on wrapped rows, leaving the final row of each paragraph unstretched. Mouse selection and cursor navigation follow the visible aligned text. Bold, italic and underline also display live, with no visible formatting codes in the prose.

## Keyboard shortcuts

- **Ctrl+J:** add chapter. **Ctrl+Shift+J:** add subsection. **F3:** rename the selected entry. **F4:** delete with confirmation.
- **Page Up / Page Down:** previous / next chapter while writing, previewing, or using the chapter list. Stops at the first/last chapter; does not reorder chapters.
- **Alt+Up / Alt+Down:** reorder the current chapter.
- **F2:** set book title and author.
- **Ctrl+B / Ctrl+I / Ctrl+U:** toggle bold, italic, or underline on selected text. With no selection, toggle the style for newly typed text. Alt+I also works for italic on terminals that treat Ctrl+I as Tab.
- **Ctrl+F / Ctrl+H:** find / find-and-replace in a chapter or the whole book.
- **F5:** switch between editing and a styled preview.
- **Ctrl+Z / Ctrl+Y:** undo / redo in the editor.
- **F7:** offline spelling manager. Select an occurrence, enter a correction, then Replace (one) or Replace all (that word throughout the chapter). Ignore word applies to the book. The manager stays open so you can select another error; Escape/Close returns to writing.
- **F8 / F9:** open the right-side Dictionary / Thesaurus tab. Select a word first to prefill the search box, or enter one there; Search/Enter performs the lookup.
- **Ctrl+S:** save. Autosave also runs every three seconds.
- **Ctrl+Shift+S:** Save As. Choose a new path to save a separate book and continue editing it.
- **Ctrl+N / Ctrl+O:** new / open book by file path.
- **Ctrl+E:** export Markdown and printable HTML beside the book.
- **Ctrl+Q:** save and quit. A failed save leaves the app open.
- **F1:** full keyboard guide. **Escape:** close a dialog.

Mouse selection and menus also work. Some terminals intercept shortcuts; the menu bar and footer provide clickable actions.

## Live spelling and basic grammar
After a short typing pause, possible spelling mistakes turn **red** and basic grammar issues receive **red underlining** in the live editor. The word at your typing cursor remains unmarked until you finish it with a space/punctuation or move away. Correcting text clears old marks immediately and checks it again in the background.

Spelling uses installed Aspell with US English and respects the book’s ignored words. Press **F7** for spelling suggestions, replacement, or Ignore word. If Aspell is missing or fails, a single warning appears per session; basic grammar checks still work.

Grammar checking is deliberately limited to repeated words, a small set of unambiguous **a/an** cases, and simple pronoun/verb agreement (such as “she are”). It is not a full grammar engine and can flag intentional repetition or dialogue. It does not automatically rewrite anything or offer grammar replacements.

Both checks run locally without uploading manuscript text. Highlights are temporary editor decorations: they do not affect saved text, bold/italic/underline formatting, undo history, preview, or exports.

## Dictionary and thesaurus panel
F8/F9 open a right-side word-tools panel with Dictionary and Thesaurus tabs. Lookups happen only on **Search** or **Enter**, never as you type or select text. Dictionary uses Free Dictionary API; synonyms use Datamuse. Only the searched word is sent, not the manuscript. Network failures appear inside the panel.

Type at least two letters (for example, `ru`) in the panel’s search box to see a scrollable offline word list. Use **Up/Down** to browse and **Tab** to fill the search box, or click a word. Choosing a suggestion does not look it up: press **Search/Enter** for definitions or synonyms. Keep typing to narrow the list; **Escape** hides it without closing the panel.

Click the manuscript to continue writing while results remain visible. Escape while focused in the panel, or Close, returns to writing. Word tools and AI chat share the right side: opening one hides the other. On narrow windows the active panel temporarily fills the workspace; Escape/Close restores the editor. Page Up/Down in the word-tools input does not change chapters.

## Optional editor word suggestions
**View → Editor word suggestions on/off** enables/disables the manuscript popup. This preference is remembered in `~/.config/amberwrite/display.json`. The toggle is only in the menu, not in the word-tools panel, and does not disable the dictionary/thesaurus search-box list.

When enabled, typing at least two letters at the end of a word opens suggestions near the writing cursor. **Up/Down** browse, **Tab** inserts the selected ending, and **Escape** dismisses the list. Enter still starts a paragraph. No suggestion is inserted automatically; accepted endings keep active formatting and can be undone with Ctrl+Z.

Both word lists work offline from the system English dictionary (`/usr/share/dict/american-english`, then `/usr/share/dict/words`), with a small built-in vocabulary if neither is available. Up to 60 prefix matches are offered, with shorter words first. The word list is loaded once in the background; no typing is sent online.

## Save As
Choose **File → Save As…** or press **Ctrl+Shift+S**, enter a new book path, and press Enter/OK. AMBERWRITE adds `.amber.json` when needed, saves all chapters, title/author, formatting and ignored words, then directs subsequent saves to the new file. Your current chapter, cursor/selection and undo history remain in place.

Existing destinations are never overwritten; choose another name to create a copy. Cancelling or a failed save leaves the current book path unchanged. The new copy starts its own version-history folder; earlier snapshots remain beside the original book. Save As does not force an additional save to the original file.

## Formatting and pages
Bold, italic and underline are saved as character ranges, separately from plain prose, and are visible while editing. Styles can overlap and span multiple paragraphs. The status bar shows active **B/I/U** typing styles, or Plain. Undo/redo includes text, styles and paragraph alignment. Clipboard copies and AI attachments remain plain text.

Typing `**`, `*` or `==` in a new version-3 document inserts literal characters, not formatting commands. Use keyboard shortcuts or the Format menu to style text. F5 remains a read-only styled preview, not a requirement for seeing styles.

The page outline is visual, not exact print pagination. HTML export preserves paragraph alignment and inline styles and starts each chapter on a new printed page; open it in a browser and print to PDF. Markdown export escapes literal marker characters and generates simple style markup, including the custom `==underline==` convention. For overlapping style boundaries or styled whitespace/newlines that Markdown cannot represent reliably, it uses an escaped HTML block; those cases need an HTML-capable Markdown reader. Markdown export does not preserve paragraph alignment.

## Find and replace
Open **Edit → Find…** (Ctrl+F) or **Edit → Find and replace…** (Ctrl+H). Enter literal text, choose **This chapter** or **Whole book**, and optionally enable **Match case** or **Whole word**, then press Find/Enter.

Results show chapter names and excerpts. Select a result to jump to and highlight its prose, or use Previous/Next. Up to 200 previews are listed; all matches still count toward Replace all. This is literal search, not a regular-expression interface.

**Replace match** changes only the selected occurrence and supports normal Ctrl+Z. Replacement text inherits the match's initial style while surrounding formatting and alignment remain intact. Empty replacement text deletes a match. Search is recomputed before replacement to avoid stale offsets.

**Replace all…** shows scope and count and requires confirmation plus a successful full-book safety snapshot. Use **File → Version history…** to revert the entire bulk operation; chapter-local Ctrl+Z is not a whole-book undo. If the safety snapshot fails, replacement is cancelled.

## Automatic snapshots and restore
**File → Version history…** lists dated, full-book snapshots with a read-only prose preview. Select a revision and choose **Restore selected…**, then confirm. Restoring replaces the entire working book, not just the visible chapter, and first snapshots its current state. Styles, chapter order, titles, alignment and ignored words are included. Failed validation or a failed safety snapshot leaves the working book unchanged.

History lives beside each book in `<book-file>.history/`, for example `my-book.amber.json.history/`. An initial saved state is captured on opening/first save, then changed saved states are captured at most once every five minutes. The latest 50 valid snapshots are retained; identical consecutive content is not duplicated. Safety snapshots before Replace all, chapter deletion and restoration bypass the five-minute interval.

Normal autosave still runs every three seconds and `.bak` remains the previous valid save. Snapshots are spaced revisions, not a recording of every keystroke. Routine snapshot errors are reported separately from a normal book-save result. Invalid history files are skipped, not used for restoration.

Back up the book **and its history folder** separately for valuable work. Local snapshots are not protection against losing the disk. They are never automatically attached to AI chat.

## Storage and privacy
Books are readable UTF-8 JSON. Saves use **version 3**, or **version 4** for books with subsections, with plain text, separate inline-formatting ranges and paragraph alignment. Versions 1 and 2 load by converting recognized paired bold/italic/underline markup; unmatched markers and unsupported structures are retained as literal text. Before the first migrated save, `<book-file>.pre-v3.bak` preserves the original bytes and is not overwritten by later saves or snapshot retention. Upgrading to version 4 similarly preserves `<book-file>.pre-v4.bak`.

**Do not open migrated books with older app versions.** Those releases cannot interpret version-3 styles and may attempt to fall back to an old `.bak`. Keep the protected migration backup if you need the original source.

Saves use atomic replacement, and `.bak` contains the previous valid save. If a book is damaged, AMBERWRITE attempts recovery from that backup and warns you. Saving over a damaged primary also preserves its bytes as `<book-file>.damaged.bak` if that file does not already exist. Recovery is the previous saved revision, not necessarily your latest keystrokes. Maintain separate backups for valuable manuscripts.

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

## Optional Puter cloud companion
Jan stays available and remains the default. Puter is an alternative **cloud backend inside the same F12 panel**, not a replacement for your local editor. No provider API key is required, but you must sign in to Puter with your own account.

### Install the optional bridge
From the project directory on Linux x86-64:

```bash
.venv/bin/python -m pip install -e .
python3 setup-puter.py
```

The installer downloads a checksum-verified Node LTS runtime and the pinned official `@heyputer/puter.js` SDK. Files stay under `~/.local/share/amberwrite/puter` (or `XDG_DATA_HOME`). It does not install system Node/npm, alter your shell profile, sign in, or make AI requests. npm lifecycle scripts are disabled, and the generated dependency lock stays in that private data directory. Jan and ordinary writing do not need this bridge.

### Select Puter and sign in
1. Reopen AMBERWRITE and press **F12 → Backend → Puter — optional cloud**. Switching backends stops the active request and clears the chat, answer and attachments; existing Jan configuration is preserved.
2. Open **Settings → Sign in**. Complete Puter's sign-in in the browser. The browser is used only for authentication; chat stays in AMBERWRITE. Escape closes the settings dialog and cancels a pending sign-in helper.
3. Click **Refresh models**, then explicitly choose a model from Puter's catalogue. No model is silently selected.
4. Review the cost/privacy notice, check **Allow sending chat and attached writing to Puter/cloud providers**, and **Save**.
5. Ask a question in the F12 panel. **Stop**, **Clear**, explicit **Attach selection**, **Insert answer**, and undo work as with Jan. **Backend → Jan** returns to your local configuration and clears cloud chat/attachments again.

To disable cloud use, uncheck the consent box in Puter Settings and Save, switch to Jan, or Disconnect. Disabling a backend or clearing chat does not erase information that has already been sent to a cloud provider.

### Allowance, pricing and stopping
Puter's “no API key” offering is **not unlimited free personal usage**. Your Puter account has a free allowance and rate limits; models can consume account credits or require payment after the allowance is exhausted. A `:free` variant may have its own provider quotas or disappear. Check [Puter's User-Pays model](https://docs.puter.com/user-pays-model/) and [limits and quotas](https://docs.puter.com/rate-limits-and-quotas/).

AMBERWRITE does not purchase credits, upgrade plans, or automatically retry failed generations or switch models. It requests at most 512 output tokens. **Stop, cancellation, timeout, app exit or a network disconnection may stop local output without stopping provider-side generation or billing.** Puter documents that an accepted request can continue and be billed even after the client stops reading it.

### Privacy and session storage
With Puter selected and consent enabled, your question, bounded conversation history, explicitly attached excerpts and any supplied web references go to Puter and its selected cloud AI provider. It is not a local/private-inference mode. Backend switches clear in-memory context so Jan conversations are not silently forwarded to Puter.

Browser sign-in stores an account credential in `~/.local/share/amberwrite/puter/auth.json`. The directory is owner-only (`0700`) and the credential file is owner-readable/writable (`0600`); this is a local file, not encrypted keychain storage. The helper reads it directly; its value is not returned to Python, printed, included in command arguments, or saved in app settings. Do not copy, sync or commit this file.

**Disconnect** removes only this app's local credential and disables its cloud consent. It does not revoke other Puter browser/device sessions; manage those through your Puter account. Reconnecting requires an explicit Sign in.

Non-secret settings are `~/.config/amberwrite/ai.json` (backend choice) and `puter.json` (model/consent), alongside the unchanged `jan.json`. These paths honor `XDG_CONFIG_HOME`.

### Web research and troubleshooting
Puter does not automatically enable web access. The existing **Web search** checkbox still explicitly sends only the current question to Exa, then shares bounded references with the chosen AI backend. Attached manuscript excerpts are not part of the search query.

- **Bridge not installed:** run `python3 setup-puter.py` from this checkout, then reopen Settings. No runtime is automatically downloaded while writing.
- **Missing/expired session:** explicitly choose Sign in again. Model refresh and chat never launch browser sign-in automatically.
- **Empty or unavailable models:** Refresh models and select an available ID; no model fallback is performed by the app.
- **Credit/quota error:** check your account or wait for the relevant allowance reset. The app will not auto-upgrade or retry.
- **Cancelled/truncated reply:** partial output is not inserted automatically or added as a successful chat turn.

Tests use fake SDK responses and a local subprocess; they never authenticate a real account or spend AI credits. Real account sign-in and generation must be verified by the user.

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
