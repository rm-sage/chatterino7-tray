# Chatterino in Twitch's chat column, driven by a userscript

Status: approved by the owner on 2026-12-25

## Why

The owner watches Twitch in Firefox on Windows (Edge occasionally) with their
own Chatterino7 build, next to the FrankerFaceZ (FFZ) and 7TV extensions. The official browser extension puts Chatterino over
Twitch's chat, but it shows the wrong streamer's chat after switching streams,
adds a second taskbar icon, opens the emote menu in an unrelated place, and
removes Twitch features such as channel points and pinned messages.

## Goals

1. The chat always belongs to the stream on screen, or isn't shown at all.
2. No extra taskbar icon while Chatterino is shown over a stream.
3. The emote menu opens docked to the side of the chat.
4. Twitch's own pins, polls, predictions, hype trains, channel points and
   rewards stay visible and usable.
5. If Chatterino isn't running or something breaks, Twitch's normal chat is there.

## Not goals

- Auto-claiming points, or using Twitch's private API.
- VODs, clips, popout chat, moderator view, Kick, embedded players, macOS, Linux.
- Submitting anything to Chatterino or 7TV, or publishing to a store.
- Replacing the official extension's code path. It stays as it is in the app,
  but must be turned off in the browser while the userscript is used.

It has failed if a message can be sent to the wrong streamer's chat, or if a
website can control Chatterino.

## Approaches considered

| | Trade-off |
|---|---|
| Forked extension | No open port and direct tab events, but Firefox needs every version signed |
| **Userscript** (owner's choice) | Fixes don't wait for signing, in any browser, but the app needs a local server |

| | Trade-off |
|---|---|
| Cover the whole chat column | Simplest, but no points, and no pins for non-moderators |
| **Keep Twitch's top and bottom bars** (owner's choice) | Keeps those features, but depends on Twitch's page layout |

## What the owner sees

```
┌ Twitch: header, pins, polls ┐
│ Chatterino: messages        │
│ Chatterino: text box        │
└ Twitch: points, settings ───┘
```

- Twitch's message list and text box are hidden, not removed.
- When a pin or poll appears, Chatterino's top edge moves down to make room.
- When something opens over the chat (Twitch's rewards, settings or prediction
  panel, FFZ's or 7TV's emote menu, a user card, FFZ's settings window),
  Chatterino steps aside and Twitch's full chat, including its text
  box, shows until the menu closes. Rewards that need text can be typed there.
  Text already typed into Chatterino is kept.
- Chatterino's emote menu docks to the side of the chat the player is on, over the
  video, with the same height as the chat. The owner has the chat on the left
  (FFZ's option), so for them that's the right side; with Twitch's normal layout
  it's the left. If the player is above or below the chat, the menu docks there.
  It moves with the chat, hides with it, and changes sides if the layout does. It
  never covers the chat: if there's little room, the menu gets narrower.
- Video fullscreen, a collapsed chat, and pages without live chat show no
  Chatterino.
- If the page's parts can't be found, Chatterino covers the whole chat column.
  If Chatterino doesn't answer for 3 seconds, Twitch's chat comes back.

Setup, once: in Chatterino, turn on **Allow the Twitch userscript** under
General → Browser Integration and press **Copy key**. Install Violentmonkey, open
the script's link, and paste the key when it asks. Turn off the official
extension. Edge also needs **Allow User Scripts** turned on for Violentmonkey.

Violentmonkey is the supported manager because its source can be checked.
Tampermonkey will probably work but isn't tested.

## How it works

### The userscript: `userscript/chatterino-twitch.user.js`

One plain JavaScript file, no build step, written from scratch (the official
extension has no license, so none of its code is copied).

- `@match https://www.twitch.tv/*`, `@noframes`, `@connect 127.0.0.1`. It also
  stops if it's in a frame, because other websites can embed Twitch's chat.
- `@inject-into content` and `@sandbox DOM`, without `unsafeWindow`, so Twitch's
  page can't reach the key. The key is only stored with `GM_setValue`, and is
  never put in the page, page storage, or logs. If the manager runs the script in
  the page's own context anyway, it doesn't ask for the key and says why.
- Only paths that are a live channel count: one name of letters, digits and
  underscores that isn't on the list of Twitch's own pages, `search` included.

It has three parts:

- **Page**: finds the chat parts, watches size and content changes
  (`ResizeObserver`, `MutationObserver`), and works out the channel from the URL,
  which it compares on every change and on a short timer. Twitch replaces these
  elements when the channel changes, so hiding is done with a stylesheet and the
  observers are attached again. Selectors live in one table.
- **State**: turns that into one complete description of what should be shown.
  It's never a series of commands, so a lost or late message is corrected by the
  next one.
- **Connection**: sends the state when it changes and every 2 seconds while the
  tab is visible, through `GM_xmlhttpRequest`. Only one request runs at a time;
  the newest state replaces a waiting one. The script keeps its own 3 second
  limit, because managers don't time out reliably: it gives up on the request,
  shows Twitch's chat, and keeps trying.

When the tab is hidden or the page closes, `show: false` skips the queue and is
sent at once. That can still get lost, so the app doesn't depend on it (see
"Staying on the right stream"). Coming back to a page sends the full state again.

### The message

`POST http://127.0.0.1:<port>/v1/state`, header `X-Chatterino-Key`, JSON body:

```json
{
  "protocol": 1,
  "tab": "random id made when the page loads",
  "seq": 42,
  "channel": "name, or null",
  "visible": true,
  "focused": true,
  "show": true,
  "chat": { "x": 0, "y": 0, "width": 0, "height": 0 },
  "player": "right",
  "page": { "width": 0, "height": 0, "dpr": 1, "screenX": 0, "screenY": 0 },
  "window": { "x": 0, "y": 0, "width": 0, "height": 0, "title": "" },
  "browser": "firefox"
}
```

These are the browser's own numbers, not converted: `chat` is the chat's position
in the page, `player` is the side of the chat the player is on (`left`, `right`,
`above`, `below`), measured from both elements, `page.screenX/Y` is Firefox's `mozInnerScreenX/Y` (missing in Edge),
and `window` is `screenX`, `screenY`, `outerWidth`, `outerHeight` and
`document.title`. Browsers scale and round these differently, so the app converts
them in one place that has its own tests.

The reply is `{"protocol": 1, "attached": true}`. Twitch's own list is only
hidden while a reply from the last 3 seconds said `attached`. If the protocols
differ, Twitch's chat stays and the script says which side needs an update.

### Working next to FFZ and 7TV

The owner uses both, with the chat on the left, so that is the main case and not
an extra. From their
source (FFZ `292b9ec`, 7TV `4b82e4d`):

- **Position is always measured, never assumed.** FFZ can change the chat's width,
  move it to the left (`layout.swap-sidebars`), or put it under or over the video
  in portrait mode, where the text box and the buttons share one row.
- **7TV draws its own message list** (`.seventv-chat-list`) inside Twitch's, and
  its own controls inside Twitch's text box and button row. So the script hides
  Twitch's outer elements, and never moves, replaces or removes any element. Both
  extensions depend on them, and on Twitch's internals, which the script leaves
  alone.
- **"Something is over the chat" is one general check**, not a list of menus: the
  script looks at what is on top at several points of the chat area. Anything that
  isn't the chat itself makes Chatterino step aside. Pins and polls only move its
  top edge, and tooltips are ignored.
- **Their settings are respected.** Something the owner has hidden with either
  extension, such as pins, polls, or the points button, stays hidden. FFZ's option
  to claim bonus points automatically keeps its button to work with.
- Their changes to messages (highlights, badges, filters) don't show in
  Chatterino, which draws its own messages. They show while it steps aside.

BTTV isn't tested. If its changes hide the parts the script needs, the whole
column is covered.

### The app: new files `src/singletons/UserscriptServer.*` and `src/widgets/StreamOverlay.*`

**Server.** Off by default. Listens on 127.0.0.1 only, on a fixed port that can
be changed in the settings. A request is refused unless all of this is true:

- it's a `POST` to the exact path, and `Host` is `127.0.0.1:<port>`
- `Origin` is missing or belongs to a browser extension, never a website or `null`
- the key matches, compared in constant time
- the body is JSON under 8 KB, and the channel is 1 to 25 letters, digits or
  underscores (Chatterino gives names such as `/whispers` a special meaning)

Header size and open connections are limited, and a connection that doesn't
finish a request in a few seconds is closed. There are no CORS headers and no
answer to preflights. The key is 32 random bytes, created when the setting is
first turned on; **New key** replaces it. If the port is taken, the settings page
says so.

Accepted risk: the script sends the key to whatever listens on that port. A program
that takes the port while Chatterino is closed can learn the key, and could then
move or hide the overlay or switch its channel, nothing more. **New key** ends that.

It doesn't use the existing `HttpServer`, which is made for short logins and only
passes on the path.

**Matching the browser window.** The page doesn't know its window handle. For each
visible top-level window of a known browser, the app works out what that browser
would report as its position and size, and picks the one that matches `window`
within 4 pixels plus 1.2% (Firefox's numbers are up to 1% off when zoomed), then
by title if several do. If a tab has no match yet and
this isn't conclusive, it uses the foreground window, but only if `focused` is
true and it is a browser. Otherwise it attaches nothing.

An existing match stays as long as that window exists, and is only replaced when a
different window matches clearly twice in a row. This matters because the browser
isn't focused while the owner types in Chatterino, and positions are briefly out
of date while a window is dragged.

**The overlay.** One per browser window, a new class. The existing
`AttachedWindow` anchors to the window's bottom edge, attaches to whatever is in
front, and is rebuilt on each switch; changing all of that would conflict more
often than a separate file. The overlay:

- is a tool window, so it has no taskbar icon
- follows the browser window's position, order, and minimized state
- ignores a `seq` older than the last one from that tab. A hidden tab can hide
  the overlay but never show or move it

**Staying on the right stream.** Each channel gets its own split, and a split
never changes its channel. A half-typed message, reply, or message history can
therefore only ever be sent to the channel it was typed in. The five most recent
are kept; one with unsent text isn't dropped first. Switching closes the previous
channel's emote menu and reply popups.

The app also doesn't rely on the page to notice that it's gone:

- When the browser window's title changes (another tab, another page) to one that
  doesn't start with the title the page last reported, sending is blocked at once,
  and the overlay hides after 150 ms unless the page confirms. Edge updates its
  window title about 0.2 seconds after the page does, so a title the page already
  reported must not count as a change.
- After 6 seconds without a message, the overlay hides.
- Channels of open background tabs stay loaded for 3 minutes after their last
  message, so that coming back is quick.

The app sets the "watching" channel too, as the extension does today.

**Emote menu.** `EmotePopup` gets a docked mode: the overlay gives it its bounds
before it's first shown, it can't be moved or resized by hand, and it doesn't
save its position over the normal emote menu's.

### Changes to existing app files

Kept small: start the server in `Application.cpp/.hpp`, settings in
`Settings.hpp`, controls in `GeneralPage.cpp`, blocking and docking in
`SplitInput.cpp/.hpp` and `EmotePopup.cpp/.hpp`, file names in `CMakeLists.txt`.
They become a second patch, `patches/0002-*.patch`, which keeps the two features
apart when fixing conflicts.

Closing Chatterino to the tray must leave the overlay working, and an open
overlay must not keep the application alive after quitting.

### Releases

- **App**: as today, both patches must apply and all tests must pass, or nothing
  is published and the installed version keeps working. Publishing without the
  second patch would silently remove the overlay, so that isn't done. The first
  release with the overlay raises `CHATTERINO_TRAY_REVISION`.
- **Userscript**: browsers update from a separate branch, `userscript-release`,
  which only the workflow writes to, after the userscript tests pass. This is its
  own job, so it doesn't need a new Chatterino release. It fails if the script
  changed without a higher `@version`. Violentmonkey checks for updates about once
  a day; there's also a button to check now.
- `FIXING.md`, `README.md` and the weekly repair task are updated for two patches.
  Today's instructions would put a fix for the first patch into the second.

## Tests

Before the part they cover is published:

- **Server**: wrong key, host, path, origin, channel and protocol, oversized,
  broken and unfinished requests are refused.
- **Position conversion**: unit tests for Firefox and Edge with zoom, maximized
  windows, 100/125/150% scaling and two monitors with different scaling.
- **App, with a real Edge and Firefox window** showing a local test page: position,
  no taskbar icon, channel switches, late and repeated messages, two windows side
  by side, a page that goes silent, a page that changes without saying so, typed
  text staying with its channel, emote menu on the player's side for each layout and
  after changing it, tray and quit.
- **Userscript, in Firefox and Chromium** against a local copy of the page
  structure: pin appears, menu opens, elements replaced, parts missing, inside a
  frame, going back, chat on the left, on the right and below the video, a panel from another
  extension over the chat, Chatterino gone, and Chatterino accepting a connection but
  never answering.

By hand, because they need the owner's PC or Twitch login: real 150% and mixed
scaling, claiming points, redeeming a reward, voting, and everything in "What the
owner sees" with FFZ and 7TV both on.

## Order of work

1. **Prove the risky parts** in a throwaway build. If one fails, stop and come
   back to the owner.
   - `GM_xmlhttpRequest` to 127.0.0.1 with Violentmonkey, in Firefox and Edge,
     without a prompt, and which headers arrive
   - finding the window by position: maximized, zoomed, side by side
   - exact placement with the chat on the left and right, in Firefox, and in Edge, which doesn't tell a page where it
     is on the screen
   - whether the test machine can switch to 150% scaling

   Done on 2026-12-25, all passed. See "Results of step 1".
2. **Stage 1**: server, overlay, right channel, no taskbar icon, docked emote
   menu, covering the whole column. Release.
3. **Capture**: the script gets a menu entry that saves the structure of the chat
   column to a file, without names, messages, or account data. The owner uses it
   while logged in, with FFZ and 7TV on, with a pin, a poll or prediction, the rewards menu, and a
   reward with text, as they come up. States that can't be captured are marked
   untested and use the "step aside" behavior.
4. **Stage 2**: Twitch's top and bottom bars. Mostly in the userscript.

## Known risks

- Twitch can change its page at any time. The fallback is full-column chat, and a
  fixed script needs no new Chatterino build.
- Browsers are tightening access to local servers. Extension requests are exempt
  today (checked in step 1), but that could change.
- Twitch, FFZ and 7TV all keep processing the hidden chat, which probably costs
  more CPU and memory than the official extension did. Stage 2 measures it, and
  the script gets a switch back to covering the whole column.
- FFZ or 7TV can change at any time too, with the same fallback.
- The patch is larger, so new Chatterino7 releases will need manual fixes more
  often.

## Results of step 1

Measured on GitHub's Windows Server 2025 machine with Firefox 162, Edge 159 and
Violentmonkey 2.50.0, logged out, at 100, 125 and 150% scaling.

- **Connection:** works in both browsers without a prompt. The same request from
  Twitch's own page does open a prompt. Neither browser sent `Origin`, and there
  was no preflight. A request that hangs can be given up on.
- **Leaving a page:** a message arrives when the tab is hidden and when going to
  another page. When a visible tab was closed, Firefox sent nothing.
- **Placement:** Firefox's `mozInnerScreenX/Y` plus the element's position, times
  `devicePixelRatio`, was within 1 pixel. For Edge, the position of the window's
  visible `Chrome_RenderWidgetHostHWND` child plus the element's position times
  `devicePixelRatio` was within 2.
- **Matching:** the right window was found side by side, 20 pixels apart, and both
  maximized (by title), at six zoom levels in Firefox. Two maximized windows with
  the same title can't be told apart by position or title.
- **What each browser reports as its window:** Firefox, `GetWindowRect` divided by
  `devicePixelRatio`. Edge, `GetWindowRect` divided by the window's scaling, or
  the DWM frame bounds if it's maximized.

Not tested: two monitors with different scaling, Edge with a sidebar or split
view (which can have several such child windows), and a real Chatterino window on
top, which stage 1's tests cover.

## Left to the builder

Port number, the exact selectors, debounce times, the emote menu's width, and
wording in the settings.
