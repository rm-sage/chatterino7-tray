"""TEMPORARY: what blocks Chatterino after its first chat"""
import os
import sys
import tempfile
import shutil
import time
from pathlib import Path

from overlay_stage import Stage, start_irc
import overlay_stage

start_irc()
browser = sys.argv[-1] if len(sys.argv) > 2 else "firefox"
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
    directory = Path(temp) / "app"
    shutil.copytree(sys.argv[1], directory)
    (directory / "modes").write_text("portable\n")
    for i in range(2):
        log = Path(temp) / f"diag{i}.txt"
        os.environ["OVERLAY_DIAG"] = str(log)
        stage = Stage(browser, directory, f"cold-{i}", 1)
        try:
            start = time.monotonic()
            stage.start_app()
            stage.start_browser()
            page = stage.open("alpha")
            print(f"== start {i}")
            page.read()
            end = time.monotonic() + 12
            while time.monotonic() < end:
                sent = time.monotonic()
                try:
                    page.repeat()
                    problem = ""
                except OSError as error:
                    problem = repr(error)
                took = time.monotonic() - sent
                if took > 0.04 or problem:
                    print(f"  at {sent - start:.2f} s: {took * 1000:.0f} ms "
                          f"{problem}", flush=True)
                time.sleep(0.1)
            end = time.monotonic() + 150
            while time.monotonic() < end and not (
                    log.exists() and "\nEND" in "\n" + log.read_text("utf-8", "replace")):
                time.sleep(1)
            print(log.read_text("utf-8", "replace") if log.exists() else "no log")
        except Exception as error:
            print("cold.py:", repr(error))
        finally:
            stage.close()
