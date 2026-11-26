# Terminal UI

The `ui` extra adds a live progress display and arrow-key menus for command-line tools:

```bash
pip install "wide-events[ui]"
```

Both draw on `Terminal.console`, the one rich console that the console log handlers of `DEFAULT_LOGGING` use as
well. Sharing it keeps log lines from overwriting the live display. It writes to stderr, so stdout stays free for
the tool's own output.

## Progress display

A `ProgressDisplay` shows one bar per workflow, and a line per finished step above the bars:

```python
from wide_events.ui import ProgressDisplay

with ProgressDisplay() as display:
    build = display.add("build", total=3)
    deploy = display.add("deploy", total=2)
    deploy.waiting_for("build")

    build.start()
    for step in ("compile", "test", "package"):
        build.started(step)
        ...
        build.finished(step)

    deploy.start()
    deploy.finished("upload")
    deploy.failed("restart")
```

```text
✓ build: compile
✓ build: test
✓ build: package
✓ deploy: upload
✗ deploy: restart
✓ build   ━━━━━━━━━━━━━━━━━━━━ 3/3 0:00:04 done
✗ deploy  ━━━━━━━━━━           1/2 0:00:01 failed at restart
```

| `ProgressBar` method | Shows |
|---|---|
| `start()` | starts the elapsed time; until then the bar waits, empty |
| `started(step)` | the running step on the side |
| `finished(step)` | a ✓ line, and advances the bar; after the last step the side shows "done" |
| `skipped(step)` | a - line, and advances the bar |
| `failed(step)` | a ✗ line, "failed at step" on the side, and stops the elapsed time |
| `status(text)` / `waiting_for(*names)` | free text on the side |

The methods are safe to call from several threads. Only one display can be on screen at a time; add bars to it
instead of opening a second one.

## Menus

`Menu` asks for one of several options with the arrow keys, on a blank screen, and returns the pick:

```python
from wide_events.ui import Menu

env = Menu("Deploy to?", ["staging", "production"]).ask()
```

A running progress display is paused while the menu asks and drawn again after. Only one menu asks at a time.
`ask()` raises `RuntimeError` when stdin is not an interactive terminal, and Ctrl-C raises `KeyboardInterrupt`.
