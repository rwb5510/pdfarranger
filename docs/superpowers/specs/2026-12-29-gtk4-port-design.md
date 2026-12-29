# GTK 4 port of the tabbed fork

## Intent

Bring upstream PDF Arranger's move to GTK 4 and libadwaita into this fork, keeping tabs, side by side and moving pages between documents. The owner's goal is to **stay close to upstream so that its future fixes are easy to bring in**.

## Goals

- The fork runs on GTK 4 / libadwaita, on Windows (the owner's platform) and Linux.
- Upstream `main` (`d2021e6` at the time of writing) is merged with a real merge commit, so git records it as an ancestor.
- Page-operation code sits where upstream keeps it, so later upstream fixes to untouched functions merge by themselves.
- Every fork behavior in `AGENTS.md` still works, including **Print Pages as Images**.

## Non-goals and anti-goals

- No new features and no redesign of tabs or side by side.
- Do not fix upstream's GTK 4 limitations. In particular, screen readers can no longer read each page thumbnail; this is accepted (builder's note: the owner was told and has not asked for a fix).
- It is a failure if the app loses a fork behavior, if the owner's installed app or `main` changes before the owner is satisfied, or if the port leaves page operations where git cannot match them with upstream.

## Constraints

- Work happens on branch `gtk4-port`. `main` moves only when the owner accepts the result. Merge it into `main` with a merge commit, never squashed or rebased, or the upstream ancestry is lost.
- `AGENTS.md` invariants hold. New open, close, drop, tab or pane rules go in `session.py` with GTK-free tests.
- The installed app and the new one share `config.ini`. Going back to the old version must not break on settings the new one wrote.
- Never send test print jobs to the owner's printers; the owner does the test print.

## Approaches

The fork moved most of upstream's `pdfarranger.py` methods (115 of 144) into `document.py`, where git cannot match them.

| | How | Trade-off |
|---|---|---|
| A. Port in place | Rewrite `document.py` and `window.py` for GTK 4 | Least work now. Upstream fixes to moved methods are copied by hand for good |
| **B. Move back, then port** (chosen) | Return page operations to `pdfarranger.py` in upstream's order, on GTK 3; then merge upstream | One extra phase; git can match the methods again |
| C. Upstream first | Take upstream's GTK 4 app and re-add tabs on top | Closest to upstream; redesigns tabs, highest risk |

The owner chose B after seeing a trial merge of this GTK 4 change. Of the 49 upstream methods changed: git applies 12–14 by itself (all 13 the fork had not edited, or all but one, depending on class layout), about 20 are edited on both sides and need a hand merge inside the method, and 15 now live in `window.py` and are ported by hand. Today git applies about 1.

## Phase 1: move page operations back (still GTK 3)

- `pdfarranger.py` gains a class, `PageOperations`, holding the methods that came from upstream, in upstream's order and under upstream's names. Fork-only page methods follow them. `Document` inherits from it.
- The application class stays in `pdfarranger.py` as its own class.
- Document-only concerns that have no upstream counterpart (construction, lifecycle, renderer ownership, tab title) may stay in `document.py`.
- This is a pure move: no behavior change. `pdfarranger.py` → `window.py` → `document.py` → `pdfarranger.py` must not become an import cycle; how to break it is the builder's choice.
- Keep `po/POTFILES.in` correct.
- Add `tests/test_session.py`, `tests/test_print.py` and `tests/test_pr_regressions.py` to the CI workflow, which does not run them today. `test_session` has been run only on Windows, without GTK; make it pass under CI as well.

**Gate:** session, core, exporter, outline, PR-regression and print tests pass; the CI GUI suite passes; the owner tries a build and sees no change.

Before phase 2, rerun a trial merge. If it is clearly worse than the figures above, stop and ask the owner; A is still available.

## Phase 2: merge upstream and port

- `git merge upstream/main`. Take upstream's GTK 4 code and helpers (`dialog_run`, `wait_async`, `box_pack_start`, `ControllerEvent`, the `IconView` subclass, libadwaita in place of libhandy) and keep fork behavior on top. Prefer upstream's way of doing a thing over a fork-specific one.
- `window.py` is fork-only and ported by hand: the tab strip and its drag and drop (reorder, move to another window, drag out), the two panes and focus outline, menus and actions, close prompts, and upstream's changes to the 15 methods that now live there.
- Page drags between documents and windows keep today's move and copy rules (`page_drag_action_is_move`).
- **Printing:** upstream's GTK 4 code on Windows replaces the custom print tab with a small dialog shown before the native print dialog. Put **Print Pages as Images** in that dialog, keep it in Preferences, and keep `tests/test_print.py` passing.
- **Windows title bar:** follow upstream: the native title bar, with the header buttons in a toolbar below it. The tab strip goes directly under that toolbar.
- **Crop and hide dialogs** become non-modal upstream. With tabs, each such dialog must keep applying to the document it was opened from, and close if that document is closed or moved to another window.
- **Waiting dialogs** must not let a second save, export or print start, or let a close skip a prompt (`SaveGate`, close order).

## Phase 2: build and tests

- Adopt upstream's CI: `gtkdriver.py` replaces dogtail; the Windows MSI is built with MSYS2 UCRT64 on `windows-latest`. Keep the fork's own tests in the workflow.
- Port the fork's GUI tests (tabs, `TestBatch17`, and fork edits to other batches) to `gtkdriver`. A test may be changed for GTK 4, but not dropped without the owner's agreement.
- Update `AGENTS.md`, `README.md` and `TESTING.md` for GTK 4.

**Gate:** all the tests above pass in CI, and the owner has checked on Windows:

1. Open several files; tabs appear and switch.
2. Side by side; drag a page from one to the other; undo.
3. Reorder a tab, drag it into its own window, drag it back.
4. Close with unsaved changes; cancel; then save.
5. Open a second PDF from Explorer; it arrives as a tab.
6. Crop, hide, find, zoom, dark theme, snap and maximize.
7. Turn on Print Pages as Images and print on a printer the owner picks.

The owner tests from the zip build, with the installed app closed, so the installation is not replaced. CI runs on this branch only when started by hand.

## Left to the builder

How `PageOperations` is laid out inside the file, how the import cycle is avoided, how the work is split into commits, and the GTK 4 widgets used for the tab strip, as long as it looks and behaves as it does now.
