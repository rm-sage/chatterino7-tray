"""TEMPORARY: takes the rules out one by one and shows which test notices"""
import os, re, subprocess, sys
from pathlib import Path
F = Path(__file__).parent.parent / "chatterino-twitch.user.js"
S = F.read_text("utf-8")
M = [
 ('frames', 'if (window.top !== window) {', 'if (false) {', 'frames'),
 ('page context', "GM_info.injectInto !== 'content'", 'false', 'frames'),
 ('key in localStorage', "GM_setValue('connection', connection);", "GM_setValue('connection', connection); localStorage.x = connection;", 'never_reaches'),
 ('key in the DOM', "GM_setValue('connection', connection);", "GM_setValue('connection', connection); document.body.dataset.x = connection;", 'never_reaches'),
 ('key in dialog', "question = `That isn't the whole key.", "question = `${answer} isn't the whole key.", 'never_reaches'),
 ('key in a global', "GM_setValue('connection', connection);", "GM_setValue('connection', connection); window.x = connection;", 'never_reaches'),
 ('key in an event', "GM_setValue('connection', connection);", "GM_setValue('connection', connection); document.dispatchEvent(new CustomEvent('x', {detail: connection}));", 'never_reaches'),
 ('several requests', '    if (!request) {\n', '    {\n', 'one_request'),
 ('oldest wins', '    if (!request) {\n      mustRepeat = false;', '    if (request) { window.old ??= state; }\n    if (!request) {\n      if (window.old) { state = window.old; window.old = null; }\n      mustRepeat = false;', 'one_request'),
 ('no visibilitychange', "document.addEventListener('visibilitychange', update);", '', 'needs_no_timer'),
 ('hidden waits in the queue', 'const isUrgent = state.visible !== sent?.visible;', 'const isUrgent = !sent;', 'hidden_tab'),
 ('hidden tab goes on', 'if (!isPageVisible() && !sent?.visible) {', 'if (false) {', 'hidden_tab'),
 ('no menus in the column', 'const MENUS = `', 'const MENUS = `x-none`; const UNUSED = `', 'steps_aside'),
 ('tooltips count', '.find((element) => !element.closest(IGNORED))', '.find(() => true)', 'tooltips'),
 ('hidden menus count', ' && isVisible(menu);', ';', 'closed_menus'),
 ('menus anywhere count', 'return m.left < right && m.right > left && m.top < bottom &&\n          m.bottom > top && isVisible(menu);', 'return isVisible(menu);', 'reports_the_channel'),
 ('fullscreen', '!document.fullscreenElement &&', '', 'fullscreen'),
 ('chat outside of the window', 'Math.min(right, innerWidth) - Math.max(left, 0) >= MIN_CHAT_SIZE', 'true', 'fullscreen'),
 ('title ignored', 'TITLE_LIMIT = 5000', 'TITLE_LIMIT = 0', 'waits_for_the_title'),
 ('title without limit', 'TITLE_LIMIT = 5000', 'TITLE_LIMIT = 1e9', 'waits_for_the_title'),
 ('title limit not per channel', 'nameChangedAt = now;', 'nameChangedAt ??= now;', 'waits_for_the_title'),
 ('no second message after a move', 'STILL_TIME = 600', 'STILL_TIME = 1e6', 'after_a_move'),
 ('no repeating', 'REPEAT_INTERVAL = 2000', 'REPEAT_INTERVAL = 1e9', 'every_two or starts_later'),
 ('waits forever', 'ANSWER_LIMIT = 3000', 'ANSWER_LIMIT = 1e9', 'never_answers'),
 ('no abort', '    control.abort();', '', 'never_answers'),
 ('reserved names', '!RESERVED.has(name)', 'true', 'reserved'),
 ('deep paths', '\\/?$/.exec', '/.exec', 'reserved'),
 ("body's chat-shell", "'.right-column .chat-shell',", "'.chat-shell',", 'reports_the_channel'),
 ('side without a player', "innerWidth / 2 ? 'right' : 'left'", "innerWidth / 2 ? 'left' : 'right'", 'player_side'),
 ('older side mixed up', 'protocol > PROTOCOL', 'protocol < PROTOCOL', 'other_protocol'),
 ('asks every time', "!GM_getValue('wasAsked')", 'true', 'cancelled'),
 ('key as typed', 'answer.replace(/[\\s"\'`“”„‘’]/g, \'\')', 'answer', 'with_spaces'),
 ('menu without id', "{id: 'switch'}", '{}', 'menu_switches'),
 ('page changed', 'observed = elements;', "observed = elements; chat?.classList.add('x');", 'nothing_of'),
 ('no observers', '    observe(parts);\n', '', 'without_the_timer'),
 ('no events', 'window.addEventListener(event, schedule', "window.addEventListener('x' + event, schedule", 'without_the_timer'),
 ('no timer', '  setInterval(update, CHECK_INTERVAL);\n', '', 'after_a_move or every_two'),
 ("Firefox's position missing", '    if (isFirefox) {\n', '    if (false) {\n', 'reports_the_channel'),
 ('column must be visible', 'chat?.closest(COLUMN) ?? chat', 'find([COLUMN]) ?? chat', 'steps_aside'),
 ('key in console on refusal', "tell('key', 'refused', connection);", "tell('key', 'refused', connection); console.warn(connection);", 'never_reaches'),
 ('never steps aside', 'isCovered(chat, column) ? null : clearSince ?? now', 'clearSince', 'steps_aside'),
 ('hardly a wait for clear', 'CLEAR_TIME = 250', 'CLEAR_TIME = 1', 'steps_aside'),
 ('clear counted from the last covered look', 'isCovered(chat, column) ? null : clearSince ?? now', 'isCovered(chat, column) ? now : clearSince ?? now', 'steps_aside'),
 ('no overlapping menus', 'return [...column.querySelectorAll(MENUS)].some((menu)', 'return [].some((menu)', 'steps_aside'),
 ('side: only above and below', 'if (overlap < c.width / 2) {', 'if (false) {', 'player_side'),
 ('side: only left and right', 'if (overlap < c.width / 2) {', 'if (true) {', 'player_side'),
 ('wrong key goes on', "GM_getValue('refused') === connection", 'false', 'wrong_key'),
 ('wrong key stops every page', "GM_getValue('refused') === connection", "GM_getValue('refused')", 'outdated or another_tab'),
 ('late refusal counts', "GM_getValue('connection') === connection", 'true', 'another_tab'),
 ('refusal not forgotten', "        GM_setValue('refused', '');\n", '', 'wrong_key'),
 ('says it every time', 'GM_getValue(name) === value', 'false', 'wrong_key or other_protocol'),
 ('auto in the advice', '\'"content" for this script', '\'"content" or "auto" for this script', 'page_context'),
 ('asks again at once', '>= ASK_INTERVAL', '> -1', 'not_answered'),
 ('never asks again', "Date.now() - GM_getValue('askedAt', 0) >= ASK_INTERVAL", "!GM_getValue('askedAt')", 'not_answered'),
 ('reload counts as an answer', 'CANCEL_TIME = 2000', 'CANCEL_TIME = 0', 'not_answered'),
 ('leaving the tab counts as an answer', "          if (isPageVisible()) {\n            GM_setValue('wasAsked'", "          if (true) {\n            GM_setValue('wasAsked'", 'not_answered'),
 ('cancel is not remembered', "GM_setValue('wasAsked', true);", '', 'cancelled'),
 ('seq falls', 'seq: ++seq', 'seq: 1e6 - ++seq', 'every_two'),
 ('move: timer not restarted', '      clearTimeout(stillTimer);\n      stillTimer = setTimeout(() => {\n', '      stillTimer ??= setTimeout(() => {\n        stillTimer = null;\n', 'after_a_move'),
 ('no scroll', "['scroll', 'resize',", "['resize',", 'without_the_timer'),
 ('no transitionend', "'transitionend', ", '', 'without_the_timer'),
 ('size not observed', '        resizes.observe(element);\n', '', 'without_the_timer'),
 ('title not observed', '    if (title) {\n', '    if (false) {\n', 'without_the_timer'),
 ('column not observed', '    if (column) {\n', '    if (false) {\n', 'without_the_timer'),
 ('no pagehide', '    isLeft = true;\n', '', 'leaving_is'),
 ('no pageshow', '    isLeft = false;\n', '', 'leaving_is'),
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
