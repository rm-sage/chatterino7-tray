"""TEMPORARY: are ci-1, ci-2 and ci-3 fixed? Also runs with the scripts of the
last round, to see that this notices the faults."""
import contextlib
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

app, browser = sys.argv[1], sys.argv[-1]
if "child" not in sys.argv:
    subprocess.run("git fetch -q --depth 1 origin 443b60c658d0d4807a68a54b8f69c5a4f7101948 || git fetch -q --unshallow origin", shell=True)
    subprocess.run("git worktree add -f ../old 443b60c6", shell=True)
    for folder in ("../old/scripts", "scripts"):
        print("#### with", folder, flush=True)
        subprocess.run([sys.executable, "-u", __file__, app, "child", folder, browser])
    sys.exit()

sys.path.pop(0)
sys.path.insert(0, str(Path(sys.argv[3]).resolve()))
import browsers, desktop, overlay_stage, test_overlay, test_tray
print("module:", test_tray.__file__)


def running(name):
    out = subprocess.run(["tasklist", "/fi", f"imagename eq {name}", "/fo", "csv", "/nh"],
                         capture_output=True, text=True).stdout
    return [line.split('","')[1] for line in out.splitlines() if name in line]


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
    directory = Path(temp) / "app"
    shutil.copytree(app, directory)
    (directory / "modes").write_text("portable\n")

    real_find = test_tray.App.find
    real_wait = test_tray.wait_for
    test_tray.App.find = lambda self, width: None
    test_tray.wait_for = lambda what, condition, timeout=30: real_wait(what, condition, 3)
    try:
        test_tray.App(directory, None, overlay_stage.ON)
    except AssertionError as error:
        print("  start failed as planned:", error)
    test_tray.App.find, test_tray.wait_for = real_find, real_wait
    time.sleep(1)
    left = running("chatterino.exe")
    print("CI-2 Chatterino still runs after a failed start:", bool(left))
    for pid in left:
        subprocess.run(["taskkill", "/f", "/pid", pid], capture_output=True)
    time.sleep(1)

    (directory / "Crashes").mkdir(exist_ok=True)
    (directory / "Crashes" / "old.dmp").write_text("x")
    stage = overlay_stage.Stage(browser, directory, "probe", 1)
    stage.start_app()
    try:
        stage.assert_no_crash()
        print("CI-3 an old crash report counts for the next attempt: False")
    except AssertionError:
        print("CI-3 an old crash report counts for the next attempt: True")
    stage.close()

    def test_that_fails(stage):
        raise RuntimeError("planned")

    def broken_shot(self, label):
        raise OSError("planned")

    real_shot, overlay_stage.Stage.shot = overlay_stage.Stage.shot, broken_shot
    try:
        test_overlay.run(test_that_fails, browser, directory, 100)
        print("CI-1 a failing screenshot ends the whole run: False")
    except OSError:
        print("CI-1 a failing screenshot ends the whole run: True")
    overlay_stage.Stage.shot = real_shot

before = set(running("firefox.exe"))
from selenium import webdriver
real_script = webdriver.Firefox.execute_async_script
def broken_script(*_):
    raise RuntimeError("planned")
webdriver.Firefox.execute_async_script = broken_script
with contextlib.suppress(RuntimeError):
    browsers.firefox(zoom=1.25)
webdriver.Firefox.execute_async_script = real_script
time.sleep(3)
left = set(running("firefox.exe")) - before
print("CI-2 Firefox still runs after a failed start:", bool(left))
for pid in left:
    subprocess.run(["taskkill", "/f", "/pid", pid], capture_output=True)

real_check, real_scale = browsers.check, desktop.set_scale
failed = []
def once(name, function):
    def call(*arguments):
        if name not in failed:
            failed.append(name)
            raise AssertionError(name + " fails once, planned")
        return function(*arguments)
    return call
for name in ("check", "scale"):
    failed.clear()
    browsers.check = once("check", real_check) if name == "check" else real_check
    desktop.set_scale = once("scale", real_scale) if name == "scale" else real_scale
    sys.argv = ["x", app, "--scale", "150", "--browser", browser, "--only", "colours"]
    try:
        test_overlay.main()
    except SystemExit as end:
        print(f"CI-1 one hiccup of {name}() ends the 150% run: {end.code != 0}")
    except AssertionError as error:
        print(f"CI-1 one hiccup of {name}() ends the 150% run: True ({error})")
real_scale(100)
