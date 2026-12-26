"""TEMPORARY: takes the rules out one by one and shows which test notices"""
import os, re, subprocess, sys
from pathlib import Path
F = Path(__file__).parent.parent / "chatterino-twitch.user.js"
S = F.read_text("utf-8")
M = [
 ('wrong key stops every page', "GM_getValue('refused') === connection", "GM_getValue('refused')", 'outdated or another_tab'),
 ('late refusal counts', "GM_getValue('connection') === connection", 'true', 'another_tab'),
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
