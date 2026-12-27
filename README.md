# Chatterino7 with close to tray and a Twitch overlay

A personal, unofficial build of [Chatterino7](https://github.com/SevenTV/chatterino7)
for Windows. It adds two things, both off by default:

- **Close to tray:** Settings → General → Close button behavior → Minimize to
  tray. Chats stay connected while Chatterino is in the tray. Click the icon (or
  start Chatterino again) to bring the window back. Right-click it to quit.
- **Chat over Twitch:** when you open a stream in the browser, Chatterino shows
  its own chat in the place of Twitch's. It always belongs to the stream on the
  screen, has no taskbar icon of its own, and its emote menu opens next to the
  chat, over the player. If Chatterino isn't running, Twitch's chat is there as
  usual.

Not affiliated with Chatterino, 7TV or Twitch. Please don't report problems with
this build to them.

## Chat over Twitch: setup, once

A small [userscript](userscript/chatterino-twitch.user.js) in the browser tells
Chatterino which stream is open and where its chat is. It's tested with Firefox
and Edge.

1. Update Chatterino. It only looks for updates when it starts: close its window,
   and if its icon is then in the tray, right-click that and choose Quit. Start
   Chatterino again, click the update button that appears at the top of its
   window, and choose Install.
2. In Chatterino, open Settings → General → Browser Integration, turn on **Allow
   the Twitch userscript**, and press **Copy key**.
3. Install [Violentmonkey](https://violentmonkey.github.io/get-it/) in the
   browser.
4. **Only in Edge, Chrome and similar browsers:** open `edge://extensions` (or
   `chrome://extensions`), then Violentmonkey's details, and turn on **Allow User
   Scripts**. Then turn Violentmonkey off and on once, or the script may not
   start.
5. Open the [script's link](https://raw.githubusercontent.com/rm-sage/chatterino7-tray/userscript-release/chatterino-twitch.user.js)
   and confirm the installation.
6. Turn off Chatterino's official browser extension, if you have it. Both at once
   would show two chats.
7. Reload Twitch tabs that were already open, because the script doesn't run in
   them yet. Then open a channel, and paste the key when the script asks for it.

On Twitch, Violentmonkey's menu has two entries of the script:

- **Show Twitch's chat in this tab:** Chatterino's chat goes away. The entry is
  then called **Show Chatterino in this tab** and brings it back. Reloading the
  page does too.
- **Enter key:** for a new key. You need it after **New key** or another port in
  Chatterino's settings: press **Copy key** again, then paste the key here.

If you leave the page while the script asks for the key, it asks again after a
minute. If you press Cancel, it doesn't ask again, and only the menu does.

### If Chatterino's chat doesn't appear

- Reload the page.
- Look at **Status** in Chatterino's settings, under Browser Integration:
  - "Off": turn on **Allow the Twitch userscript**.
  - "Port … is used by another program": choose another port. The script needs the
    new port too, so press **Copy key**, then use **Enter key** on Twitch.
  - "Ready on port …": Chatterino is waiting for the script. If you changed the
    port or the key, use **Copy key** and **Enter key** here as well.
- Click Violentmonkey's icon while Twitch is open (it may be behind the browser's
  puzzle-piece button). If its menu doesn't list "Chatterino for Twitch", check
  steps 4 and 5.
- In a private window, the browser has to allow Violentmonkey first, in the
  extension's details.

### What the script sends

The channel's name, the page's title, the sizes and positions of the window, the
page and the chat, and whether the tab is in front. It sends that only to
Chatterino on the same computer (127.0.0.1), and nothing about your account.
Chatterino only accepts messages with the key, and none from websites.

If Chatterino is closed, another program on the computer could take its port, and
would then get these messages and the key. With the key it could only move or hide
the chat over the browser or switch its channel. **New key** makes the old one
useless.

### Known limits

- Everything in Twitch's chat column is behind Chatterino's chat: points,
  predictions, pinned messages, the chat settings, and probably the button that
  collapses the chat. Use "Show Twitch's chat in this tab" for them.
- Only normal channel pages work, not videos, clips, the chat in its own window or
  the moderator view.
- Other browsers: Chrome, Brave, Vivaldi, Opera and Waterfox are known, but not
  tested. For any other one, turn on "Attach to any browser" in the same settings.
- It doesn't work with Firefox's `privacy.resistFingerprinting`, which is on by
  default in LibreWolf: that hides where the window and the chat are.
- Two Twitch pages in a split view aren't supported.
- In pages up to about 500 pixels wide, there's no room for the emote menu next
  to the chat.
- In a narrow window, a question that the page asks in a small window of the
  browser can be covered for about 5 seconds. In Firefox, the chat can cover
  suggestions of the address bar.
- The first chat after starting the PC can take 2 to 5 seconds. Chatterino doesn't
  react during that time.
- While you drag a Firefox window, the chat follows a few milliseconds late.
- A click on the chat also brings its browser window to the front. That doesn't
  work if a window of a program that runs as administrator, or of a second Firefox
  that runs separately, lies over it.
- If the browser's window title doesn't begin with the page's title, the chat can
  stay for up to 6 seconds after its tab was closed, or 2 seconds if the next tab
  is a stream too. Firefox shows that title by default, also in private windows,
  but its setting `privacy.exposeContentTitleInWindow` or an extension can change
  that.
- Some commands use Chatterino's own window, also when you type them in the chat
  over Twitch: `/clearmessages` clears the chat that's selected there, and
  `/popup` without a name opens that one. The card from `/usercard` is for the
  right channel, but doesn't close or hide together with the chat over Twitch.
- Text that you typed but didn't send is lost if you close the browser window or
  turn off the setting.
- A `/watching` split in Chatterino changes to the stream whose chat was shown
  last over the browser.
- Cancel in Chatterino's settings doesn't undo the very first change of a setting,
  so check that "Allow the Twitch userscript" is as you want it.

## How it stays up to date

This repository only has the two [patches](patches) and the userscript, not
Chatterino's source code. [A workflow](.github/workflows/update.yml) runs every
day. When there's a new stable Chatterino7 release, it

1. applies the patches, merging them if the code around them changed,
2. builds Chatterino and runs the patches' unit tests,
3. tests [closing to the tray](scripts/test_tray.py), and
   [the chat over Twitch](scripts/test_overlay.py) with real Firefox and Edge
   windows,
4. publishes a release, which the installed application offers as an update.

If any step fails, nothing is published, the installed version keeps working,
and an issue labeled `update-failed` is opened. [FIXING.md](FIXING.md) describes
how to resolve it.

Browsers and Twitch change without a new Chatterino7, too. So
[another workflow](.github/workflows/monthly.yml) runs all tests once a month,
and opens an issue labeled `monthly-test-failed` if something doesn't work
anymore.

The userscript has [its own workflow](.github/workflows/userscript.yml), so it
can be fixed without a new Chatterino. After its tests pass, the script goes to
the branch `userscript-release`, and Violentmonkey updates it from there, usually
within a day.

## License

The patches are under the [same MIT license](https://github.com/SevenTV/chatterino7/blob/chatterino7/LICENSE)
as Chatterino.
