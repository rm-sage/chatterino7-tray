"""TEMPORARY: what makes the chat late while Firefox is dragged"""
import math, os, shutil, sys, tempfile, time
from pathlib import Path
import desktop
from overlay_stage import Stage, start_irc
start_irc()
name = sys.argv[-1]
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
    directory = Path(temp) / "app"
    shutil.copytree(sys.argv[1], directory, ignore=shutil.ignore_patterns("*.pdb"))
    (directory / "modes").write_text("portable\n")
    for red in ("", "drag", "", "drag"):
        for has_script in (True, False):
            os.environ["OVERLAY_RED"] = red
            stage = Stage(name, directory, "probe", 1)
            try:
                page, overlay = stage.begin(has_script=has_script)
                desktop.show_windows_while_dragging()
                left, top, right, _ = desktop.frame(page.hwnd)
                start = (right - 260, top + 18)
                path = [(start[0] + int(300 * math.sin(i / 25)),
                         start[1] + int(100 * math.sin(i / 14)) + 101) for i in range(380)]
                with desktop.Watcher(lambda: (desktop.frame(page.hwnd)[:2], desktop.rect(page.hwnd)[:2],
                                              desktop.rect(overlay)[:2]), 0.001) as watcher:
                    desktop.drag(start, path, 0.016)
                    time.sleep(0.5)
                first = watcher.log[0]
                offset = [b - a for a, b in zip(first[1][0], first[1][2])]
                ok = lambda v: all(abs(v[2][i] - v[0][i] - offset[i]) <= 2 for i in (0, 1))
                spans = watcher.spans(lambda v: not ok(v))
                print(f"== script {has_script}, without timer {red == 'drag'}: {len(spans)} times, "
                      f"all {sum(spans)*1000:.0f} ms, longest {[round(s*1000) for s in sorted(spans)[-5:]]}")
                # The longest one in detail
                run, best = [], []
                for at, v in watcher.log:
                    if ok(v):
                        run = []
                    else:
                        run.append((round((at - first[0]) * 1000), v))
                        if len(run) > len(best):
                            best = list(run)
                if has_script and name == "firefox":
                    from collections import Counter
                    print("    page in window, as the messages say:", Counter(
                        (m["page"]["screenX"] - m["window"]["x"], m["page"]["screenY"] - m["window"]["y"])
                        for m in page.app.messages))
                if has_script:
                    for at, v in best[:12]:
                        print("    ", at, "frame", v[0], "rect", v[1], "chat", v[2])
                    if stage.pages[0].app.messages:
                        base = time.time() - time.monotonic()
                        print("    messages at", [round((m["at"] - base - first[0]) * 1000) for m in page.app.messages if m["at"] - base > first[0]][:60])
            except Exception as error:
                print("probe:", repr(error))
            finally:
                stage.close()
