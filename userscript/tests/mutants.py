"""TEMPORARY: takes the rules out one by one and shows which test notices"""
import os, re, subprocess, sys
from pathlib import Path
F = Path(__file__).parent.parent / "chatterino-twitch.user.js"
S = F.read_text("utf-8")
M = [
 ('side: any overlap counts', 'overlap >= c.width / 2 && c.width >= p.width * 0.75', 'overlap >= c.width / 2', 'player_side'),
 ('side: only above and below', 'overlap >= c.width / 2 && c.width >= p.width * 0.75', 'true', 'player_side'),
 ('side: only left and right', 'overlap >= c.width / 2 && c.width >= p.width * 0.75', 'false', 'player_side'),
 ('side without a player', "innerWidth / 2 ? 'right' : 'left'", "innerWidth / 2 ? 'left' : 'right'", 'player_side'),
 ('late cancel asks twice', "        GM_setValue('askedAt', Date.now());\n        cancelTimer", '        cancelTimer', 'long_time'),
 ('clock set back', "Math.abs(Date.now() - GM_getValue('askedAt', 0))", "(Date.now() - GM_getValue('askedAt', 0))", 'clock'),
 ('going back counts as an answer', 'clearTimeout(cancelTimer);', '', 'not_answered'),
 ('leaving the tab counts as an answer', '    if (!isPageVisible()) {\n      clear', '    if (isLeft) {\n      clear', 'not_answered'),
 ('asks again at once', '>= ASK_INTERVAL', '> -1', 'not_answered'),
 ('never asks again', "Math.abs(Date.now() - GM_getValue('askedAt', 0)) >= ASK_INTERVAL", "!GM_getValue('askedAt')", 'not_answered'),
 ('reload counts as an answer', 'CANCEL_TIME = 2000', 'CANCEL_TIME = 0', 'not_answered'),
 ('cancel is not remembered', "GM_setValue('wasAsked', true)", '0', 'cancelled'),
 ('asks every time', "!GM_getValue('wasAsked')", 'true', 'cancelled'),
 ('move: timer not restarted', '      clearTimeout(stillTimer);\n      stillTimer = setTimeout(() => {\n', '      stillTimer ??= setTimeout(() => {\n        stillTimer = null;\n', 'after_a_move'),
 ('no second message after a move', 'STILL_TIME = 600', 'STILL_TIME = 1e6', 'after_a_move'),
 ('window x is wrong', 'x: screenX,', 'x: 0,', 'reports_the_channel'),
]
survived = []
try:
    for name, old, new, tests in M:
        assert S.count(old) == 1, (name, S.count(old))
        F.write_text(S.replace(old, new), "utf-8")
        out = subprocess.run([sys.executable, "-m", "pytest", "-q", "--tb=short", "-k", tests, str(F.parent / "tests")],
                             capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
        failed = re.findall(r"^(?:FAILED|ERROR) \S+::(\S+)", out, re.M)
        lines = re.findall(r"^(?:>|E) +(.*)", out, re.M)
        where = re.findall(r"^userscript\S*test_userscript.py:(\d+): in (test_\w+)", out, re.M)
        print(("NOTICED " if failed else "SURVIVED"), "|", name, "|", ", ".join(dict.fromkeys(failed)), where)
        for line in lines[:3]: print("      ", line[:200])
        sys.stdout.flush()
        if not failed: survived.append(name)
finally:
    F.write_text(S, "utf-8")
print("survived:", survived)
