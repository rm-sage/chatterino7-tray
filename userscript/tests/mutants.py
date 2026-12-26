"""TEMPORARY: takes the rules out one by one and shows which test notices"""
import os, re, subprocess, sys
from pathlib import Path
F = Path(__file__).parent.parent / "chatterino-twitch.user.js"
S = F.read_text("utf-8")
M = [
 ("frames", "if (window.top !== window) {", "if (false) {", "frames"),
 ("page context", "GM_info.injectInto !== 'content'", "false", "frames"),
 ("key in localStorage", "GM_setValue('connection', connection);", "GM_setValue('connection', connection); localStorage.x = connection;", "never_reaches"),
 ("key in the DOM", "GM_setValue('connection', connection);", "GM_setValue('connection', connection); document.body.dataset.x = connection;", "never_reaches"),
 ("key in console on refusal", "tell('key');", "tell('key'); console.warn(connection);", "never_reaches"),
 ("key in dialog", "question = `That isn't the whole key.", "question = `${answer} isn't the whole key.", "never_reaches"),
 ("key in a global", "GM_setValue('connection', connection);", "GM_setValue('connection', connection); window.x = connection;", "never_reaches"),
 ("key in an event", "GM_setValue('connection', connection);", "GM_setValue('connection', connection); document.dispatchEvent(new CustomEvent('x', {detail: connection}));", "never_reaches"),
 ("several requests", "    if (!request) {\n", "    {\n", "one_request"),
 ("oldest wins", "    if (!request) {\n      mustRepeat = false;", "    if (request) { window.old ??= state; }\n    if (!request) {\n      if (window.old) { state = window.old; window.old = null; }\n      mustRepeat = false;", "one_request"),
 ("no visibilitychange", "document.addEventListener('visibilitychange', update);", "", "hidden_tab"),
 ("hidden waits in the queue", "const isUrgent = state.visible !== sent?.visible;", "const isUrgent = !sent;", "hidden_tab"),
 ("hidden tab goes on", "if (!isPageVisible() && !sent?.visible) {", "if (false) {", "hidden_tab"),
 ("never steps aside", "if (isCovered(chat, column)) {", "if (false) {", "steps_aside"),
 ("no menus in the column", "const MENUS = `", "const MENUS = `x-none`; const UNUSED = `", "steps_aside"),
 ("no wait for clear", "CLEAR_TIME = 250", "CLEAR_TIME = 0", "steps_aside"),
 ("tooltips count", ".find((element) => !element.closest(IGNORED))", ".find(() => true)", "tooltips"),
 ("hidden menus count", " && isVisible(menu);", ";", "closed_menus"),
 ("menus anywhere count", "return m.left < right && m.right > left && m.top < bottom &&\n          m.bottom > top && isVisible(menu);", "return isVisible(menu);", "reports_the_channel"),
 ("fullscreen", "!document.fullscreenElement &&", "", "fullscreen"),
 ("chat outside of the window", "Math.min(right, innerWidth) - Math.max(left, 0) >= MIN_CHAT_SIZE", "true", "fullscreen"),
 ("title ignored", "TITLE_LIMIT = 5000", "TITLE_LIMIT = 0", "waits_for_the_title"),
 ("title without limit", "TITLE_LIMIT = 5000", "TITLE_LIMIT = 1e9", "waits_for_the_title"),
 ("title limit not per channel", "nameChangedAt = now;", "nameChangedAt ??= now;", "waits_for_the_title"),
 ("no second message after a move", "STILL_TIME = 600", "STILL_TIME = 1e6", "after_a_move"),
 ("no repeating", "REPEAT_INTERVAL = 2000", "REPEAT_INTERVAL = 1e9", "every_two or starts_later"),
 ("waits forever", "ANSWER_LIMIT = 3000", "ANSWER_LIMIT = 1e9", "never_answers"),
 ("no abort", "    control.abort();", "", "never_answers"),
 ("reserved names", "!RESERVED.has(name)", "true", "reserved"),
 ("deep paths", "\\/?$/.exec", "/.exec", "reserved"),
 ("body's chat-shell", "'.right-column .chat-shell',", "'.chat-shell',", "reports_the_channel"),
 ("side without a player", "innerWidth / 2 ? 'right' : 'left'", "innerWidth / 2 ? 'left' : 'right'", "player_side"),
 ("nearest side", "distances[side] > distances[best]", "distances[side] < distances[best]", "player_side"),
 ("wrong key goes on", " || GM_getValue('problem') === 'key'", "", "wrong_key"),
 ("says it every time", " || GM_getValue('problem') === problem", "", "wrong_key or other_protocol"),
 ("older side mixed up", "protocol > PROTOCOL", "protocol < PROTOCOL", "other_protocol"),
 ("asks every time", "!GM_getValue('wasAsked')", "true", "cancelled"),
 ("key as typed", "answer.replace(/[\\s\"'`“”„‘’]/g, '')", "answer", "with_spaces"),
 ("menu without id", "{id: 'switch'}", "{}", "menu_switches"),
 ("page changed", "observed = elements;", "observed = elements; chat?.classList.add('x');", "nothing_of"),
 ("no observers", "    observe(parts);\n", "", "without_the_timer"),
 ("no events", "window.addEventListener(event, schedule", "window.addEventListener('x' + event, schedule", "without_the_timer"),
 ("no timer", "  setInterval(update, CHECK_INTERVAL);\n", "", "after_a_move or every_two"),
 ("Firefox's position missing", "    if (isFirefox) {\n", "    if (false) {\n", "reports_the_channel"),
 ("column must be visible", "chat?.closest(COLUMN) ?? chat", "find([COLUMN]) ?? chat", "steps_aside"),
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
