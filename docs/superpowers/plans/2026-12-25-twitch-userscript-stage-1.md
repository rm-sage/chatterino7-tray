# Twitch Userscript, Stage 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Chatterino covers Twitch's chat column in Firefox and Edge, always with the right channel, without a second taskbar icon, and with the emote menu docked on the player's side.

**Architecture:** A userscript sends a complete description of the page to a small HTTP server in Chatterino. A pure `StreamTracker` decides which browser window it belongs to and what to show; a `StreamOverlay` window per browser window shows it. Everything that decides something is free of Win32 and widgets, so it can be unit-tested.

**Tech Stack:** C++23, Qt 6 (Widgets, Network), Boost.Beast parser, OpenSSL `CRYPTO_memcmp`, Win32; plain JavaScript for Violentmonkey; Python + Selenium tests; GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-25-twitch-userscript-design.md` (read it first, including "Results of step 1")

**Not in this plan:** Twitch's top and bottom bars (stage 2) and the page capture (step 3). They get their own plan, because stage 2 depends on what the capture shows.

## Global Constraints

- Windows only. Everything new in the app is inside `#ifdef USEWINSDK` or has no effect elsewhere; the tree must still compile without it.
- Nothing is submitted to Chatterino, 7TV, FFZ or a store. Push only to `rm-sage/chatterino7-tray`.
- Copy no code from the official extension (no license).
- Server: 127.0.0.1 only, off by default, default port `38917`, key 32 random bytes, body under 8 KB (8192), headers under 8 KB, 16 connections, 3 s per request.
- Channel names: `^[a-z0-9_]{1,25}$` after lower-casing.
- Timing: state every 2 s; script gives up after 3 s; overlay hides after 6 s of silence; 150 ms after an unconfirmed title change; background channels stay 3 min; 5 most recent splits.
- Matching tolerance per number: 4 px + 1.2% of its absolute value.
- A split in the overlay never changes its channel.
- Don't install, start or stop Chatterino on the owner's PC. The app can only be built in CI.
- Commits use the no-reply address already configured, and end with the `Co-Authored-By` line in use on this branch.
- `CHATTERINO_TRAY_REVISION` belongs to patch 1; patch 2 must not touch `TrayFork.hpp`.

## Review Focus

1. A browser on a monitor left of or above the main one (negative coordinates): the overlay lands on the chat. Test in Task 2.
2. The key is pasted with spaces, quotes or a line break: it still works. Test in Task 8.
3. Chatterino is started or restarted while a stream is already open: chat attaches within 5 s without reloading the page. Test in Task 9 (`test_with_the_real_userscript`) and Task 8.
4. Another program's window lies over the browser: the overlay must not cover it. Test in Task 9.
5. The chat is very narrow (FFZ can set its width): the overlay never becomes wider than the chat. Test in Task 9.

## How to build and test

App code is written in `source/` (branch `tray`, ignored by the outer repository): commit 1 is the tray patch, commit 2 is this feature, amended by each task. After each app task, from `source/`:

```sh
rm ../patches/*.patch
git format-patch --zero-commit -N --no-signature --full-index -o ../patches c7/v2.5.6..tray
cd .. && git add patches && git commit && git push origin twitch-userscript
gh workflow run update.yml --ref twitch-userscript -f force=true
```

"Run CI" below means this, then waiting in the background. Runs from this branch can't publish: `publish` requires `refs/heads/tray`. A run takes about 20 minutes, so write a task's tests and code together and prove a test can fail by naming, in the commit message, the line you removed to see it fail, for Tasks 3, 5 and 6. Python and JavaScript tests run in CI too, in under 5 minutes.

The throwaway tests (`common.py`, `connection.py`, `geometry.py`, `matching.py`, `scale.py`) are on the branch `spike/userscript` until Task 10. They show how to drive both browsers, install Violentmonkey, find the coloured marker and change the scaling.

## Files

| File | Responsibility |
|---|---|
| `source/src/util/StreamState.{hpp,cpp}` | The message: struct, strict JSON parsing |
| `source/src/util/BrowserWindows.{hpp,cpp}` | Pure: match a message to a window, screen positions, docking |
| `source/src/singletons/UserscriptServer.{hpp,cpp}` | HTTP, key check, limits |
| `source/src/singletons/StreamTracker.{hpp,cpp}` | Pure: which overlay shows what, and when it hides |
| `source/src/widgets/StreamOverlay.{hpp,cpp}` | The window: splits, blocking, emote menu |
| `source/src/singletons/StreamOverlays.{hpp,cpp}` | Joins them; Win32 events and window list; settings |
| `source/tests/src/{StreamState,BrowserWindows,UserscriptServer,StreamTracker,StreamOverlay}.cpp` | Unit tests |
| `userscript/chatterino-twitch.user.js` | The userscript |
| `userscript/tests/{test_userscript.py,page.html}` | Its tests |
| `scripts/test_overlay.py`, `scripts/browsers.py` | Real app + real browsers |
| `.github/workflows/userscript.yml` | Tests and releases the userscript |

---

### Task 1: The pipeline handles two patches and runs unit tests

**Files:**
- Modify: `scripts/prepare.sh`, `.github/workflows/update.yml`, `FIXING.md`
- Test: `scripts/test_prepare.sh`

**Interfaces:**
- Produces: CI job `unit-tests`, running `chatterino-test.exe --gtest_filter=StreamState*:BrowserWindows*:UserscriptServer*:StreamTracker*:StreamOverlay*:SplitInput*:Updates.*`

- [ ] **Step 1: Write `scripts/test_prepare.sh`.** It copies `scripts/` and `patches/` to a temporary folder, runs `prepare.sh <work> <tag>` there (tag as an argument, default `v2.5.6`), and checks two cases, with n the number of files in `patches/`: unchanged patches exit 0; with the last one added again as `9999-copy.patch` (which `git am --3way` silently skips) it exits 1 and prints `expected n+1 commits, got n`.
- [ ] **Step 2: Run it.** `bash scripts/test_prepare.sh`. Expected: the second case fails, because `prepare.sh` exits 0.
- [ ] **Step 3: In `prepare.sh`, after `git am`,** compare `git -C "$src" rev-list --count "$tag..HEAD"` with the number of files in `patches/` and fail with `::error::expected N commits, got M`. Say "patches" in its comments and errors.
- [ ] **Step 4: Run it again.** Expected: both cases pass.
- [ ] **Step 5: In `update.yml`:**
  - `concurrency.group: update-${{ github.ref }}`, so branch runs don't hold up the daily run
  - new job `unit-tests` (needs `prepare`, same `if` as `build`, parallel to it): the same steps up to "Install dependencies", then configure in `build-test` with `-DBUILD_TESTS=On -DBUILD_APP=OFF -DBUILD_WITH_CRASHPAD=Off`, without LTO, sccache key `sccache-tests-<qt version>`. Copy the CRT into `build-test/bin` before building, as upstream's `test-windows.yml` does. A separate job, because `BUILD_TESTS` puts test-only code into the application.
  - run the filter above with `QT_QPA_PLATFORM=minimal`, and fail if the exit code isn't 0, or if a name in the filter whose `tests/src/<name>.cpp` exists has no line starting with `[       OK ] <name>` (a suite that got lost in a merge would pass otherwise). A failed run is repeated up to 2 times with a `::warning::`, so a hiccup doesn't hold back an upstream release
  - `publish` needs `[prepare, build, unit-tests]`; `report` needs all four
- [ ] **Step 6: In `FIXING.md`,** replace the single `git am`/amend recipe with one that applies `0001-*`, fixes and amends it, then does the same with `0002-*`, and checks that two files come out. Give each patch its own "must keep doing" list; for patch 2: a split never changes its channel, sending is blocked while unconfirmed, the server stays on 127.0.0.1 with every check, no taskbar icon. "The fork is no longer needed" becomes "drop patch 1 only". The revision is always raised in patch 1. Whoever changes `prepare.sh` runs `scripts/test_prepare.sh` with the current tag.
- [ ] **Step 7: Run CI.** Expected: `unit-tests` runs the existing `SplitInput*` and `Updates.*` tests and passes; `build` passes; `publish` is skipped.
- [ ] **Step 8: Commit** `Prepare the pipeline for a second patch`.

### Task 2: Message, window matching and positions

**Files:**
- Create: `src/util/StreamState.{hpp,cpp}`, `src/util/BrowserWindows.{hpp,cpp}`, `tests/src/StreamState.cpp`, `tests/src/BrowserWindows.cpp`
- Modify: `src/CMakeLists.txt` (after `singletons/Updates.hpp` and in the `util/` list, never next to `CloseToTray`), `tests/CMakeLists.txt` (next to `NativeMessaging.cpp`, not at the marker where upstream adds files)

**Interfaces (namespace `chatterino`):**

```cpp
enum class PlayerSide : uint8_t { Left, Right, Above, Below };
enum class BrowserKind : uint8_t { Firefox, Chromium };

struct StreamState {
    QString tab;
    qint64 seq{};
    QString channel;  // lower case; empty if the page isn't a channel
    bool visible{}, focused{}, show{};
    QRectF chat;
    PlayerSide player{};
    QSizeF page;
    double dpr = 1;
    std::optional<QPointF> pageScreen;  // Firefox only
    QRectF window;
    QString title;
    BrowserKind browser{};
};
enum class StateError : uint8_t { Malformed, WrongProtocol };
Expected<StreamState, StateError> parseStreamState(const QByteArray &json);

using WindowId = quintptr;
struct BrowserWindow {  // physical pixels
    WindowId id{};
    BrowserKind browser{};
    QRect rect, frame;  // GetWindowRect, DWMWA_EXTENDED_FRAME_BOUNDS
    double scale = 1;   // GetDpiForWindow / 96
    bool maximized{}, minimized{};
    QString title;
    std::vector<QRect> pages;  // visible Chrome_RenderWidgetHostHWND children
};
enum class MatchKind : uint8_t { None, Position, Title, Ambiguous };
struct WindowMatch { MatchKind kind{}; WindowId id{}; };
WindowMatch matchWindow(const StreamState &state, std::span<const BrowserWindow> windows);
bool titleBelongsTo(const QString &windowTitle, const QString &pageTitle);
std::optional<QRect> chatOnScreen(const StreamState &state, const BrowserWindow &window);
QRect dockedMenu(const QRect &chat, PlayerSide side, int wanted, const QRect &browserFrame);
```

Rules the tests pin:
- **JSON values** (Task 8 sends exactly this): `browser` is `firefox` or `chromium`; Edge sends `chromium`. Every field is always there, except `page.screenX/screenY`, which Chromium leaves out. Without a visible chat, `chat` is all zeros, `player` is `right` and `show` is false, and the parser accepts that.
- **Reported window size:** Firefox: `rect / dpr`. Chromium: `rect / scale`, or `frame / scale` if maximized. Only windows with the same `browser` and not minimized count. If none matches by position, the only window whose size matches and whose title belongs to the page is taken as `Title`: what a browser reports on a second monitor with other scaling wasn't measured. If the only position match doesn't have the page's title while another window has its size and title, it's `Ambiguous`.
- **`chatOnScreen`:** Firefox: `(pageScreen + chat) * dpr`. Chromium: the one entry of `pages` whose size is within 4 px of `page * dpr`, plus `chat * dpr`; none or several give `nullopt`. `nullopt` as well if the result isn't inside `frame` with 4 px of slack.
- **`titleBelongsTo`:** starts with the page title; an empty page title never belongs.
- **`dockedMenu`:** same top and height as the chat for left/right, same left and width for above/below; `wanted` limited to the space up to the edge of `browserFrame`; touches the chat, never overlaps it.

- [ ] **Step 1: Write `tests/src/StreamState.cpp`.** One valid message is the base; each case changes one thing.

```cpp
TEST(StreamState, ParsesAValidMessage)    // every field of the spec's example, player "right"
TEST(StreamState, ParsesChromiumWithoutScreenPositionAndWithoutAChat)
TEST(StreamState, NullChannelIsEmpty)
TEST(StreamState, LowercasesTheChannel)   // "ForSen" -> "forsen"
TEST(StreamState, RefusesBadChannels)     // "/whispers", "a b", "", 26 letters, "ä", 5
TEST(StreamState, RefusesWrongTypes)      // seq "1", visible 1, chat [], player "up", browser "opera"
TEST(StreamState, RefusesUnusableNumbers) // dpr 0, -1, 1e9; negative chat size; tab over 64 characters
TEST(StreamState, ReportsWrongProtocol)   // protocol 2 -> WrongProtocol, missing -> Malformed
```

- [ ] **Step 2: Write `tests/src/BrowserWindows.cpp`** with numbers measured in step 1 of the spec:

```cpp
TEST(BrowserWindows, FirefoxZoomedAt150Percent)
// dpr 1.3636, error {1, 1, 12, 8} still matches
TEST(BrowserWindows, EdgeMaximizedUsesTheFrame)
// rect {-8,-8,1936,1048}, frame {0,0,1920,1032}, reported {0,0,1920,1032}
TEST(BrowserWindows, WindowsTwentyPixelsApart)      // Position, the right one
TEST(BrowserWindows, BothMaximizedGoesByTitle)      // Title
TEST(BrowserWindows, SameTitleIsAmbiguous)          // Ambiguous, id 0
TEST(BrowserWindows, OtherBrowsersAndMinimizedDontCount)
TEST(BrowserWindows, ChatPositionFirefox)
// pageScreen {68,113}, chat {0,50,200,300}, dpr 1 -> QRect(68,163,200,300)
TEST(BrowserWindows, ChatPositionEdge)
// dpr 1.25, pages {{91,210,1100,640}, {0,0,300,640}}, page {880,512} -> the first
TEST(BrowserWindows, EdgeWithTwoEqualPagesGivesNothing)
TEST(BrowserWindows, MonitorLeftOfAndAboveTheMainOne)  // window at {-1920,-400}
TEST(BrowserWindows, SecondMonitorWithOtherScaling)
// Edge, rect x 2020, scale 1.5: reported x 1347 -> Position, x 1987 -> Title
TEST(BrowserWindows, ChatOutsideTheWindowGivesNothing)
TEST(BrowserWindows, MenuOnEachSide)
// chat {0,100,340,900}, frame {0,0,1920,1032}, wanted 300:
// Right {340,100,300,900}; chat on the right edge + Left: directly left of it
TEST(BrowserWindows, MenuGetsNarrowerWhenSpaceIsTight)  // 180 px left -> width 180
TEST(BrowserWindows, TitlePrefix)
// "x - Twitch — Mozilla Firefox" / "x - Twitch" true; "" false
```

- [ ] **Step 3: Implement both files.** `QJsonValue::toInt()` returns a default for a wrong type, so check `isDouble()`, `isBool()` and `isString()` first.
- [ ] **Step 4: Run CI.** Expected: `StreamState*` and `BrowserWindows*` pass.
- [ ] **Step 5: Commit** as patch 2, `feat: show the chat over Twitch in the browser`. Later tasks amend it.

### Task 3: The server

**Files:** Create `src/singletons/UserscriptServer.{hpp,cpp}`, `tests/src/UserscriptServer.cpp`; modify both CMake lists.

**Interfaces:**
- Consumes: `parseStreamState`
- Produces:

```cpp
class UserscriptServer : public QObject {
public:
    /// Returns whether the overlay is shown for this state.
    using Handler = std::function<bool(const StreamState &)>;
    UserscriptServer(QByteArray key, Handler handler, QObject *parent = nullptr,
                     std::chrono::milliseconds requestTimeout = std::chrono::seconds{3});
    bool listen(quint16 port);  // 0 = any
    void close();               // also drops open connections
    quint16 port() const;       // 0 if not listening
    void setKey(QByteArray key);
};
QByteArray generateUserscriptKey();  // 32 bytes, base64url without padding (43 characters)
```

| Request | Reply |
|---|---|
| fine | 200 `{"attached":true\|false,"protocol":1}` |
| other path / method | 404 / 405 |
| `Host` isn't exactly one `127.0.0.1:<port>`, or `Origin` is anything but missing, `moz-extension://…` or `chrome-extension://…` | 403 |
| key missing, repeated or wrong | 401 |
| malformed body or state | 400 |
| body or headers over 8192 bytes | 413 / 431 |
| other protocol | 409 `{"protocol":1}` |

Checks run in this order: method and path, `Host` and `Origin`, key, body. Every reply has `Connection: close` and no CORS header.

- [ ] **Step 1: Write the tests** with a raw `QTcpSocket` and a helper `QByteArray exchange(quint16 port, const QByteArray &raw)` that pumps `processEvents` (`waitForReadyRead` would block the server's own thread).

```cpp
TEST(UserscriptServer, AcceptsAValidState)          // handler called once, "attached":true
TEST(UserscriptServer, BodyInTheSamePacketAsHeaders)
TEST(UserscriptServer, BodyInSeveralPackets)
TEST(UserscriptServer, RefusesPathMethodHostAndOrigin)
// GET, OPTIONS, "/v1/state/", Host "localhost:p", "evil.com", two Hosts,
// Origin "https://www.twitch.tv", "null", "http://127.0.0.1:p"
TEST(UserscriptServer, RefusesWrongKeys)
// none, empty, prefix, longer, two headers; and a server without a key refuses everything
TEST(UserscriptServer, RefusesBrokenBodies)         // "{", "[]", channel "/whispers" -> 400
TEST(UserscriptServer, RefusedRequestsNeverReachTheHandler)
TEST(UserscriptServer, RefusesTooMuch)              // 8193 byte body, 9 KB of headers
TEST(UserscriptServer, AnswersOtherProtocols)       // 409
TEST(UserscriptServer, ClosesUnfinishedRequests)    // timeout 100 ms
TEST(UserscriptServer, LimitsConnections)           // the 17th is closed at once
TEST(UserscriptServer, KeepsNoClosedSockets)        // after 50 requests: findChildren<QTcpSocket *>() is empty
TEST(UserscriptServer, ReportsATakenPort)           // a second listen() on the port is false
TEST(UserscriptServer, CloseDropsConnections)
TEST(UserscriptServer, OldKeyStopsWorking)          // setKey
TEST(UserscriptServer, OnlyListensOnLoopback)       // serverAddress() == LocalHost
```

- [ ] **Step 2: Implement it.** `QTcpServer` + `boost::beast::http::request_parser<string_body>` with `eager(true)` (without it a body that arrives with its headers is never read), `header_limit(8192)`, `body_limit(8192)`. The socket owns its parser and timer and is deleted on disconnect. Compare lengths, then `CRYPTO_memcmp`; if the server's own key is empty, answer 401 to everything. Copy the state and finish with the parser before calling the handler, because it can start a nested event loop. Don't log the key or headers.
- [ ] **Step 3: Run CI.** Expected: `UserscriptServer*` passes. If `ReportsATakenPort` fails because Windows shares the port, set `SO_EXCLUSIVEADDRUSE` on a native socket and pass it with `setSocketDescriptor`.
- [ ] **Step 4: Commit** (amend patch 2).

### Task 4: Small hooks in Split, SplitInput and EmotePopup

**Files:**
- Modify: `src/widgets/splits/SplitInput.{hpp,cpp}` (`openEmotePopup` at 530, `handleSendMessage` at 564), `src/widgets/splits/Split.{hpp,cpp}` (`runCommand` at 492, `showChangeChannelPopup` at 1032), `src/widgets/dialogs/EmotePopup.{hpp,cpp}` (constructor near 400, `saveBounds` at 1258)
- Test: `tests/src/SplitInput.cpp`

**Interfaces — Produces:**

```cpp
// SplitInput, public
bool sendBlocked = false;
std::function<std::optional<QRect>()> emotePopupDock;  // logical coordinates
EmotePopup *emotePopup() const;  // may be null; never keep the pointer
// Split, public
void lockChannel();  // "Change channel" does nothing from now on
// EmotePopup
EmotePopup(QWidget *parent = nullptr, std::optional<QRect> dock = std::nullopt);
void setDock(QRect bounds);
```

- [ ] **Step 1: Write the tests.** Add `using SplitInput::handleSendMessage;` to `TestSplitInput`. Its `input` isn't the split's own, just like in a reply popup, so this covers those too.

```cpp
TEST_F(SplitInputCompletionTest, BlockedSendKeepsTheText)
{
    this->input.insertText("hello");
    this->split.getInput().sendBlocked = true;
    EXPECT_EQ("", this->input.handleSendMessage({}));
    EXPECT_EQ("hello", this->input.getInputText());
}
TEST_F(SplitInputCompletionTest, LockedChannelHasNoDialog)
// lockChannel(); changeChannel(); split.findChildren<BaseWindow *>().size() is unchanged
// (SelectChannelDialog has no Q_OBJECT, so it can't be searched for)
```

- [ ] **Step 2: Implement the hooks.**
  - `handleSendMessage`, first statement: `if (this->split_->input_->sendBlocked) { return ""; }`. Any other text opens an error dialog. The `runCommand` hotkey gets the same check, since it can send typed text.
  - `openEmotePopup`: read `split_->input_->emotePopupDock`; pass the bounds to the constructor, and call `setDock` before `show()`. If docked and already visible, close it instead, because a frameless menu has no close button.
  - `EmotePopup`, docked: flags `{Frameless, DisableLayoutSave}` plus `Qt::Tool` and `WA_QuitOnClose` off; `setInitialBounds(dock, BoundsChecking::Off)` instead of the saved bounds; `saveBounds()` returns early. `setDock` calls both `setInitialBounds` (not shown yet) and `setGeometry` (already shown).
  - Without a dock function, nothing behaves differently.
- [ ] **Step 3: Run CI.** Expected: all `SplitInput*` tests pass, old ones included.
- [ ] **Step 4: Commit** (amend patch 2).

### Task 5: StreamTracker, the part that keeps the chat on the right stream

**Files:** Create `src/singletons/StreamTracker.{hpp,cpp}`, `tests/src/StreamTracker.cpp`; modify both CMake lists.

**Interfaces:**
- Consumes: Task 2
- Produces:

```cpp
struct Placement {
    QString channel;
    QRect chat;  // physical
    PlayerSide player{};
    QRect browserFrame;
    bool operator==(const Placement &) const = default;
};
class OverlayView {
public:
    virtual ~OverlayView() = default;
    virtual void show(const Placement &placement) = 0;  // also unblocks
    virtual void block() = 0;  // keep showing, refuse to send
    virtual void hide() = 0;
    virtual bool isShown() const = 0;  // false too if the owner closed it (Alt+F4)
};
class StreamTracker {
public:
    using Clock = std::chrono::steady_clock;
    using Windows = std::function<std::vector<BrowserWindow>()>;
    using Foreground = std::function<WindowId()>;
    using MakeView = std::function<std::unique_ptr<OverlayView>(WindowId)>;
    StreamTracker(Windows windows, Foreground foreground, MakeView makeView);

    bool handle(const StreamState &state, Clock::time_point now);  // = attached
    void titleChanged(WindowId id, const QString &title, Clock::time_point now);
    void moved(const BrowserWindow &window, Clock::time_point now);
    void minimized(WindowId id);
    void closed(WindowId id);
    void tick(Clock::time_point now);
    std::optional<Clock::time_point> nextDeadline() const;
    QStringList warmChannels(Clock::time_point now) const;  // heard of in the last 3 min
};
```

Rules, each with a test. "Showable" means the message has `visible` and `show`.
1. **Order:** a `seq` not above the tab's last one changes nothing, and returns whether that tab is shown now.
2. **Which window:** a tab without one gets a `Position` or `Title` match; otherwise the foreground window, if `focused` and it's in the list; otherwise nothing. If it's a `Position` match and the window's title doesn't belong to the tab, that first message shows nothing: it's shown at the second such message in a row, or at once when the window's title changes to one that belongs to it. A tab with one keeps it until a different window matches in two messages in a row. The first of those neither shows nor moves anything (hiding still works). When the tab changes window, the old window's view is hidden at once if it still shows that tab.
3. **Which tab:** a window shows one tab. A different showable tab takes over if the window's title belongs to it, or doesn't belong to the current tab (then rule 3a applies). If the title belongs to both, the longer page title wins ("Twitch" is also the start of "TwitchFan - Twitch").
   **3a. A title that doesn't fit:** a message whose title the window's title doesn't belong to never unblocks and never shows anything new at its first arrival, whichever tab it's from. It needs a second such message of the same tab in a row, for the same window, without a title change of that window in between and not while the 150 ms of rule 5 run. A tab that was just closed can't send that second one. A title change counts here even if nothing is shown. Also, the window must really be the tab's: the match is this window, or it's the foreground window and the tab is `focused`; `Ambiguous` or no match isn't enough. None of this affects a view that already shows this tab, unblocked.
4. **Hiding:** a message that isn't showable hides the overlay only if it comes from the tab that is shown.
   - Exception: it's `visible`, the window's title belongs to it (rule 3 decides if it belongs to the current tab too; with equal titles the new one wins), and the window is really the tab's (as in 3a). Then this page is in front but doesn't want a chat over it (chat collapsed, a menu open, no channel): it becomes the window's tab, and the view hides. Otherwise the chat of a tab that was just closed could lie over it for 6 s.
5. **Title change:** The tracker remembers each window's title. If `handle`, or `tick` before it places a waiting message (rule 8), finds another one in the list, that counts as the title change, before the message is looked at; a `titleChanged` with a title that is known already changes nothing. A page title that is just "Twitch" (still loading, or the home page) doesn't count as belonging here, neither for the current tab nor for another: many titles start with it. In rules 3 and 4 it does count.
   - The new title belongs to the current tab's last reported title: a pending hide is cancelled, and the view is shown again if that tab's last message was showable. Otherwise nothing happens.
   - It belongs to another tab *of this window* whose last message was showable and is less than 6 s old: that one takes over at once.
   - Anything else: block, and hide 150 ms later, unless a newer showable message from the current tab arrives *whose title the window's title belongs to*. Other messages, from any tab, only update the stored state: a message sent just before the tab was closed must not unblock it. After the hide, a showable message whose title fits shows it again at once; one whose title doesn't fit goes by rule 3a.
6. **Silence:** hidden 6 s after the last message of the tab.
7. **Moving:** the overlay moves with the browser window's frame, without waiting for the page. If the frame's size changed, it keeps its distance to the frame's side that's away from the player (right side for `PlayerSide::Left`, left side otherwise), and to the top.
8. **Old positions:** during a drag or resize, the page's numbers lag behind.
   - Chromium: the page's place comes from the window itself, so what `chatOnScreen` gives is always used.
   - Firefox: it's used if the message's `window` fits the current rectangle within 4 physical px, or if the frame has been still for 500 ms. A frame counts as still until a change is seen (in `moved` or in the list, also while nothing is shown), and again after minimizing. So a constant offset, from zoom or a monitor with other scaling, only matters right after a move.
   - Otherwise the message couldn't be placed. If the tab is already shown in its window, the view keeps its place from rule 7 but takes the message's channel, and the reply is attached. If it isn't shown, nothing is shown yet.
   - 500 ms after the first message that couldn't be placed, but not before the frame has been still for 500 ms: if the tab's last message is showable, didn't come before the last change of the frame (the same moment is fine), may be shown by rules 3 to 5, and `chatOnScreen` gives a position for it, it's placed now. Otherwise the view hides.
9. **Minimizing** hides at once. Until it's restored, `moved` is ignored and messages only update the stored state; the first showable message afterwards places it from the current frame.
10. `show` is only called if the placement changed, the view is blocked, or `isShown()` is false.

- [ ] **Step 1: Write the tests** with a fake view that records its calls, a list of fake windows, and a hand-moved clock.

```cpp
TEST(StreamTracker, ShowsTheChannel)
TEST(StreamTracker, LateMessageCantBringBackTheOldChannel)
// seq 5 "b", then seq 4 "a" -> still "b"
TEST(StreamTracker, SwitchingTabsInOneWindow)
// A "a", B "b"; window title B's; a late visible message from A changes nothing
TEST(StreamTracker, EdgeTitleArrivesAfterThePage)
// page reports "New", 211 ms later titleChanged("New - Microsoft Edge") -> no block()
TEST(StreamTracker, OtherTabBlocksThenHides)        // block at once, hide at 150 ms, not at 149
TEST(StreamTracker, ConfirmedTitleKeepsShowing)     // message with the new title after 100 ms
TEST(StreamTracker, MessageWithTheOldTitleDoesntConfirm)  // stays blocked, hidden at 150 ms
TEST(StreamTracker, TitleThatComesBackCancelsTheHide)     // old title again after 100 ms
TEST(StreamTracker, KnownTabTakesOverOnTitleChange)
// without a new message; not if it's in another window or its last message is 6 s old
TEST(StreamTracker, HiddenTabCantHideAnotherOne)
TEST(StreamTracker, SilentPageDisappears)           // shown at 5.9 s, hidden at 6 s
TEST(StreamTracker, WakesFromSleep)                 // clock jumps 8 h: hidden, next message shows it
TEST(StreamTracker, PositionWithAnotherTitleWaits)
// first message shows nothing; the second does, or titleChanged to the tab's title
TEST(StreamTracker, KeepsItsWindowDuringADrag)      // one odd match doesn't switch, two do
TEST(StreamTracker, TypingInChatterinoKeepsIt)      // focused false, foreground is another window
TEST(StreamTracker, AmbiguousUsesTheFocusedWindow)  // and nothing if not focused
TEST(StreamTracker, TwoWindowsShowTwoStreams)
TEST(StreamTracker, FollowsTheBrowser)              // frame +30,+40 -> chat +30,+40
TEST(StreamTracker, StalePositionDuringADrag)
// frame +30, old position in the message -> not hidden, not moved back; a new channel switches
TEST(StreamTracker, NoPositionForHalfASecondHides)
TEST(StreamTracker, LongDragNeverHides)
// 3 s, a move every 16 ms, a message 40 ms late every 200 ms, tick at nextDeadline(); Firefox and Chromium
TEST(StreamTracker, OneMessageAfterMaximizingIsEnough)
// other scaling, never a Position match: placed at once (Chromium) or 500 ms later (Firefox), no hide
TEST(StreamTracker, ResizingKeepsTheSideOfTheChat)
TEST(StreamTracker, LateMessageOfAClosedTab)
// each shows nothing: another known tab's during the 150 ms; over a hidden view; 50 ms after the hide
TEST(StreamTracker, SecondMessageWithAnotherTitleShows)   // unless the title changed in between
TEST(StreamTracker, TabDraggedOutDoesntComeBack)          // Ambiguous, old position, after the hide
TEST(StreamTracker, PageInFrontWithoutAChatHidesAClosedOne)
// closed tab says y, title "x - Twitch"; the tab in front has the same title: show false, or no channel -> hidden.
// visible false, another window, or a shorter title -> still shown
TEST(StreamTracker, NoticesATitleChangeInTheList)         // before titleChanged(); that then does nothing
TEST(StreamTracker, TwitchIsNoTitleToTrust)               // "Twitch" -> "Twitch (service) - Wikipedia": blocked, hidden
TEST(StreamTracker, NoPositionMeansNotAttached)     // a tab that isn't shown yet -> false
TEST(StreamTracker, TabDraggedToAnotherWindow)
// first message shows nothing, second shows it there; the old window's view stays hidden
TEST(StreamTracker, MinimizeAndRestore)             // moved to -32000 -> no call; then the right place
TEST(StreamTracker, ShowsAgainIfTheViewWasClosed)
TEST(StreamTracker, ClosedWindowDropsItsView)       // and a later message is safe
TEST(StreamTracker, BackgroundChannelsStayThreeMinutes)
```

- [ ] **Step 2: Implement it.** No Qt widgets, no Win32, no timers of its own.
- [ ] **Step 3: Run CI.** Expected: `StreamTracker*` passes.
- [ ] **Step 4: Commit** (amend patch 2).

### Task 6: StreamOverlay, the window

**Files:** Create `src/widgets/StreamOverlay.{hpp,cpp}`, `tests/src/StreamOverlay.cpp`; modify both CMake lists.

**Interfaces:**
- Consumes: `OverlayView`, `Placement`, `dockedMenu`, the hooks of Task 4
- Produces:

```cpp
class StreamOverlay : public BaseWindow, public OverlayView {
public:
    explicit StreamOverlay(WindowId browser);
    void show(const Placement &placement) override;
    void block() override;
    void hide() override;
    void restack();  // directly above the browser window
    Split *currentSplit() const;
    QStringList channels() const;  // most recent first
};
```

- [ ] **Step 1: Write the tests.** Copy the mock application from `tests/src/SplitInput.cpp`, with a `MockTwitchIrcServer` subclass whose `getOrAddChannel` returns one `mock::MockChannel` per name and keeps it: the base class returns null, and a real `TwitchChannel` would need emote providers the mock doesn't have. Open the menu through a `SplitInput` subclass with `using SplitInput::openEmotePopup;`, called through a member pointer.

```cpp
TEST_F(StreamOverlayTest, OneSplitPerChannel)
// "a", "b", "a": the same Split object for "a", and its channel never changed
TEST_F(StreamOverlayTest, TextStaysWithItsChannel)
// type "hi" in "a", show "b": input empty; show "a": "hi"
TEST_F(StreamOverlayTest, KeepsFiveAndNotDropsUnsentText)
// text in "a", then b..f: "a" still there, "b" dropped
TEST_F(StreamOverlayTest, BlockedUntilShownAgain)
// block(): sendBlocked; header, messages and user cards disabled; the text box keeps its
// focus and accepts text. show(): everything enabled, focus unchanged
TEST_F(StreamOverlayTest, FocusDoesntFollowToAnotherChannel)
// text box of "a" focused, show "b": no text box has the focus
TEST_F(StreamOverlayTest, ReplyPopupWithTextComesBack)
// text in a popup's input; show "b" then "a", and hide() then show(): visible, text kept
TEST_F(StreamOverlayTest, HidingBlocksToo)
TEST_F(StreamOverlayTest, SwitchingClosesTheEmoteMenu)
TEST_F(StreamOverlayTest, DoesntKeepTheApplicationAlive)
// Qt::Tool set, WA_QuitOnClose off
```

- [ ] **Step 2: Implement it.**
  - Constructor: `BaseWindow({Frameless, TopMost, DisableLayoutSave, ClearBuffersOnDpiChange})`, then in the body `setWindowFlags(Qt::Tool | Qt::FramelessWindowHint)`, `WA_ShowWithoutActivating`, `WA_QuitOnClose` off. `TopMost` only stops BaseWindow from changing the order itself; `setWindowFlags` removes the real hint. Say so in a comment. Override `drawOutline` to draw nothing.
  - Title `Chatterino - <channel>`; the tests in Task 9 read it.
  - A `QStackedWidget` with one `Split` per channel: `setChannel(getOrAddChannel(name))` once, then `lockChannel()`, and `emotePopupDock` set. Pass the channel itself, never the "watching" one. If `channelChanged` ever fires with another name, delete that split.
  - `block()` sets `sendBlocked` and disables the split's header, pinned banner, `ChannelView`s and user cards, never the overlay or a text box: Qt takes the focus from a disabled widget and doesn't give it back, and titles change in the middle of typing.
  - Showing another channel clears the keyboard focus instead of passing it on. Otherwise, half a message typed during a raid would end up in the next channel. Qt moves the focus by itself when a focused widget is hidden, so clear it explicitly.
  - Position with `SetWindowPos` in physical pixels, `SWP_NOACTIVATE`, if `GetWindowRect` differs from the wanted rectangle (never compare with the last one requested). Read it again and repeat once, and once more in a queued call after `WM_DPICHANGED`: on a monitor with other scaling, Qt resizes the window by itself. The same goes for a visible emote menu. `setMinimumSize(1, 1)`, so a narrow chat isn't exceeded.
  - Switching: close emote menus of the split and of its reply popups (`findChildren<SplitInput *>()`), hide popups that contain text, `deleteLater()` the other `DraggablePopup`s and `close()` the rest. Hiding hides them all, since they are windows of their own. Remember per split which popups the overlay hid (`QPointer`s, without emote menus) and show them again with their channel, without activating them.
  - Dropping a split: never while `QApplication::activeModalWidget()` or `activePopupWidget()` is set (its dialogs live on the stack).
  - Emote menu: 300 logical pixels wanted, repositioned with the overlay, hidden with it. Convert to logical coordinates of the menu's screen. `restack()` also puts visible menus directly above the overlay, and runs after a menu is shown; BaseWindow drops the owner of such windows, so they'd stay behind the browser.
  - Deactivation: `unpause()` and `updateLastReadMessage()`, as `Window::event` does. Activation: `restack()`, which then puts the browser directly below the overlay, so the overlay never floats over a third window.
  - `getGIFTimer()->registerOpenOverlayWindow()` while visible, or emotes freeze when "animate only when focused" is on.
- [ ] **Step 3: Run CI.** Expected: `StreamOverlay*` passes.
- [ ] **Step 4: Commit** (amend patch 2).

### Task 7: StreamOverlays, settings and startup

**Files:**
- Create: `src/singletons/StreamOverlays.{hpp,cpp}`
- Test: `tests/src/StreamOverlays.cpp` (add it to `tests/CMakeLists.txt` and to the test filter in `update.yml`)
- Modify: `src/singletons/Settings.hpp` (after line 933), `src/widgets/settingspages/GeneralPage.cpp` (inside `#ifdef Q_OS_WIN`, after "Attach to any browser", 991-996), `src/Application.{hpp,cpp}`, `src/CMakeLists.txt`

**Interfaces:**
- Consumes: Tasks 2 to 6
- Produces:

```cpp
class StreamOverlays : public QObject {
    Q_OBJECT
public:
    StreamOverlays();
    ~StreamOverlays() override;
    static StreamOverlays *instance();  // null if not running
    QString status() const;
    QString connectionKey();  // "<port>:<key>", creates the key if needed
    void renewKey();
Q_SIGNALS:
    void statusChanged();
};
// Settings.hpp
BoolSetting userscriptEnabled = {"/misc/userscript/enabled", false};
IntSetting userscriptPort = {"/misc/userscript/port", 38917};
pajlada::Settings::Setting<QString> userscriptKey{"/misc/userscript/key", ""};
```

The key is a plain `Setting`, not a `QStringSetting`: those are restored when the settings dialog is cancelled, which would bring back an old key after "Copy key". Call `requestSave()` after creating it. The copied text includes the port, so that a changed port reaches the script.

- [ ] **Step 1: Implement `StreamOverlays`.**
  - Window list: visible top-level windows of `firefox.exe`, `msedge.exe`, `chrome.exe`, `brave.exe`, `vivaldi.exe`, `opera.exe`, `librewolf.exe`, `waterfox.exe`; any program if `attachExtensionToAnyProcess` is on (Chromium if its window class is `Chrome_WidgetWin_1`). Close every process handle.
  - `SetWinEventHook`, out of context, for location, reorder, foreground, name, minimize, and destroy of known browser windows; a `QTimer` set to `nextDeadline()`; a 1 s timer as a fallback while an overlay is visible. Check `IsWindow` and the process id, since handles are reused.
  - The tracker deletes a view as soon as its window is gone, also when a message arrives before the destroy event. A menu or dialog of that overlay may be running then, and its event loop returns into the overlay's splits. So the factory given to the tracker returns a small `OverlayView` that passes everything on to a `StreamOverlay`. Its destructor calls `hide()` (which closes menus and dialogs) and hands the overlay to `StreamOverlays`, which deletes it from a timer once `StreamOverlay` says that windows can be deleted. `closed(id)` is called at once, and windows that are gone aren't listed.
  - When the application quits: stop the server, hooks and timers and hide all overlays, then delete everything, the tracker first. If a call to the tracker is running or a dialog of an overlay is still open, leave it all alive instead: Qt emits `aboutToQuit` before it ends nested event loops, and at log-off at any moment.
  - Test (`tests/src/StreamOverlays.cpp`, only the waiting overlays; no hooks, no real windows): a dialog runs with `exec()` in an overlay, the view is deleted: the dialog closes, the overlay is hidden at once and deleted only after `exec()` has returned.
  - Before every `listen`, create and save the key if it's empty.
  - Rebinding the port waits 500 ms after a change; the spin box changes it on every keystroke. Retry `listen` every 5 s while it's enabled and the port is taken.
  - Keep `ChannelPtr`s for `warmChannels()`. Set the watching channel on `show`, as `NativeMessaging.cpp` does.
  - `status()`: `Off`, `Ready on port 38917`, or `Port 38917 is used by another program`.
- [ ] **Step 2: Wire it into `Application`,** as a `unique_ptr` member after `nmServer`, without a getter in `IApplication` (that breaks upstream's mocks). Create it after `initNm`, inside `!isFramelessEmbed`, and not if `dontSaveSettings`. In `aboutToQuit()`, reset it after `ABOUT_TO_QUIT.store(true)` and before `windows->closeAll()`, which doesn't know about these windows.
- [ ] **Step 3: Add the settings:** checkbox **Allow the Twitch userscript**, port 1024 to 65535, buttons **Copy key** and **New key** in one row, a line with `status()` that follows `statusChanged`, and a link to the userscript with "Turn off the browser extension while using it." The key is never shown.
- [ ] **Step 4: Run CI.** Expected: builds, `test_tray.py` still passes (server off, nothing changed).
- [ ] **Step 5: Commit** (amend patch 2).

### Task 8: The userscript

**Files:** Create `userscript/chatterino-twitch.user.js`, `userscript/tests/page.html`, `userscript/tests/test_userscript.py`, `scripts/browsers.py`, `.github/workflows/userscript.yml` (tests only for now)

**Interfaces:**
- Consumes: the message and replies of Tasks 2 and 3
- Produces: `browsers.py`: `firefox(prefs={}, zoom=None)`, `edge(prefs={}, zoom=None)` (Selenium drivers from the runner's `GECKOWEBDRIVER`/`EDGEWEBDRIVER`), `marker_rect(color) -> (left, top, right, bottom)` from a screenshot

Header: `@match https://www.twitch.tv/*`, `@noframes`, `@inject-into content`, `@sandbox DOM`, `@connect 127.0.0.1`, `@grant` for `GM_xmlhttpRequest`, `GM_setValue`, `GM_getValue`, `GM_registerMenuCommand`, `@version 1.0.0`, `@downloadURL`/`@updateURL` `https://raw.githubusercontent.com/rm-sage/chatterino7-tray/userscript-release/chatterino-twitch.user.js`.

Decisions:
- **Selectors,** first visible one wins, looked up again every time. Chat: `.right-column .chat-shell`, `.channel-root__right-column`, `section[data-test-selector="chat-room-component-layout"]`. Column: `.right-column`. Player: `.persistent-player`, `.video-player__container`, `.channel-root__player`. Never a bare `.chat-shell`: an FFZ add-on puts one on `body`.
- **Channel:** exactly one path part that matches, isn't reserved, and a visible chat at least 100×100. Reserved: `_deck activate annual-recap bits bits-checkout claim directory dj-program dj-signup downloads drops email-unsubscribe embed event friends gl inventory jobs messages moderator p partner payments popout prime privacy products redeem search settings store stream subs subscriptions turbo unsubscribe videos wallet`.
- **`show`** is false when hidden, in `document.fullscreenElement`, switched off from the menu, something is over the chat, or the page's title is still just "Twitch", for at most 5 s after the page loaded or the channel changed. Such a title doesn't say which tab is in front, so a loading tab that's closed again could leave its chat over the next page. The title arriving is a change like any other and is sent at once.
- **Pages without a channel** (home page, directory) send messages too, with `visible` true and `show` false: that removes the chat of a tab that was just closed.
- **Side of the player:** the player scrolls with the page while the chat stays, so its vertical position must not matter while the two are next to each other. Above or below, by their vertical centres, only in the portrait layout: their horizontal ranges overlap by at least half of the chat's width, and the chat is at least 0.75 times as wide as the player. Otherwise left or right, by their horizontal centres. (In windows under 920 px, Twitch puts the 340 px chat over one side of a player of full width.) Without a player: right if the chat is in the left half of the page, else left.
- **Over the chat:** 3×5 points, 8 px inside the chat. The first element from `elementsFromPoint` that isn't in `.ffz__tooltip, #seventv-tooltip-container, .tw-tooltip-wrapper, [role="tooltip"], .celebration__overlay` decides: outside the column means yes. Inside it, yes if it's in, or a visible match overlaps the chat for: `[role="dialog"], [data-a-target="emote-picker"], .ffz--emote-picker, .viewer-card, .chat-settings__popover, [data-a-target="chat-settings-balloon"], .reward-center__content, #community-tab-content`. Steps aside at once, comes back after 250 ms clear.
- **Changes** are noticed through `ResizeObserver`, `MutationObserver` (chat column, `<title>`), `transitionend`, `scroll`, `resize`, `visibilitychange`, `pagehide`, `pageshow`, and a 200 ms timer that compares the URL, the rectangles, `screenX/Y`, `outerWidth/Height` and `mozInnerScreenX/Y`, because no event reports an address change or a moved window. 600 ms after the last change of the window's position or size, the message is sent once more, even if nothing else changed: the tracker needs a second message for a tab dragged into another window, and doesn't trust Firefox's position until the window has been still for 500 ms.
- **Way back:** the overlay covers Twitch's own buttons in this stage, so the menu has **Show Twitch's chat in this tab** / **Show Chatterino in this tab**, registered with a fixed `id`, so that the new text replaces the old one. Also **Enter key**. Nothing of Twitch's is hidden in this stage.
- **Key:** asked for with `prompt` on the first live channel, only if `GM_info.injectInto` is `content` and `window.top === window`. Accepts `port:key` after removing spaces, line breaks and quotes. On 401 it says once that the key is wrong and stops asking until the menu is used. On 409 it says which side is older.

- [ ] **Step 1: Write `page.html`** (right column with chat, player, buttons that open a dialog in and outside the column, a tooltip, classes to swap sides, portrait layout and collapse; `pushState` navigation that replaces the chat element) and `test_userscript.py`. The tests load the script behind stand-ins for `GM_*` and a local server that records messages, in Firefox and Edge:

```python
def test_reports_the_channel()             # /ForSen -> "forsen", rect equals getBoundingClientRect, browser
def test_reserved_and_deep_paths()         # /directory, /search, /forsen/videos -> channel None, show False, chat zeros
def test_waits_for_the_title()             # "Twitch": show False; "x - Twitch": True at once; still "Twitch" after 5 s: True
def test_missing_parts()                   # first selector missing: the next one; none: show False
def test_channel_change_without_reload()   # within 0.5 s, although the chat element is replaced
def test_player_side()                     # right column "left", swapped "right", portrait "above"/"below"
def test_steps_aside_and_returns()         # dialog outside, dialog inside, emote picker
def test_tooltips_are_ignored()
def test_closed_menus_are_ignored()        # present with display:none
def test_fullscreen_and_collapsed()
def test_repeats_after_a_move()            # window moved: one message at once, one more 600 ms after the last change
def test_hidden_tab_is_reported_at_once()  # within 0.3 s, visible False
def test_going_back()
def test_one_request_at_a_time_and_the_newest_wins()
def test_server_that_never_answers()       # abandoned after 3 s, goes on afterwards
def test_server_starts_later()             # attached within 5 s, no reload
def test_not_in_frames_or_page_context()   # no prompt, no request
def test_key_with_spaces_and_quotes()
def test_wrong_key_asks_once()
def test_menu_switches_to_twitch_chat()   # and only one of the two entries is there
def test_nothing_of_the_page_is_changed()  # the chat's outerHTML is the same before and after
def test_key_never_reaches_the_page()      # not in the DOM, localStorage or console
```

- [ ] **Step 2: Add `userscript.yml`:** on push to `tray` and `twitch-userscript` with changes in `userscript/**`, `scripts/browsers.py` or the workflow itself, and on dispatch; Windows; runs the tests in both browsers in parallel. A separate job that doesn't block runs the script in real Violentmonkey 2.50.0 on a live Twitch channel, logged out, against a recording server, to see whether the real selectors match.
- [ ] **Step 3: Run it.** Expected: the tests fail, as there's no script.
- [ ] **Step 4: Write the script.** One file, three parts: page, state, connection.
- [ ] **Step 5: Run it.** Expected: all pass in both browsers, and the live job reports a channel, a chat rectangle and a side.
- [ ] **Step 6: Commit** `Add the Twitch userscript`.

### Task 9: Real app, real browsers

**Files:** Create `scripts/test_overlay.py`; modify `.github/workflows/update.yml` (after "Test close to tray"), `scripts/test_tray.py` (`App.__init__` takes extra settings; `SetProcessDpiAwarenessContext(-4)` instead of `SetProcessDPIAware()`; `find` compares with the width times the window's scaling)

**Interfaces:**
- Consumes: `browsers.py`, `App` from `test_tray.py`, the `Chatterino - <channel>` title

The test page is the coloured marker page from the throwaway tests. The test reads the page's numbers with Selenium and sends the messages itself, so it controls their order. The overlay is found by title and process.

In `update.yml` it's a step of its own with its own time limit. Each case gets up to 3 attempts, each with a new app and browser; passing only on a retry prints a `::warning::`, and three failures fail the job. A single hiccup must not hold back an upstream release.

- [ ] **Step 1: Write the tests,** each in Firefox and Edge unless noted:

```python
def test_covers_the_chat()            # within 2 px: normal, maximized, zoom 90 and 125, chat left and right
def test_narrow_chat()                # 120 px wide: the overlay is exactly as wide
def test_no_taskbar_icon()            # WS_EX_TOOLWINDOW, not WS_EX_APPWINDOW
def test_changes_channel()            # the title follows; a late and a repeated message change nothing
def test_text_stays_with_its_channel() # type "hi" in "a"; in "b" Ctrl+A, Ctrl+C copies nothing; back in "a" it copies "hi"
def test_with_the_real_userscript()   # page.html and the real script, whose requests a proxy passes to the app:
                                      # key entered as port:key, appears, follows pushState, hides on /directory,
                                      # back within 5 s after the app restarts, without a reload
def test_two_windows_side_by_side()   # two overlays, each on its own window
def test_page_goes_silent()           # hidden after 6 to 7.5 s
def test_other_tab_without_a_message()  # hidden within 1 s of the native title changing
def test_follows_and_minimizes()      # move the browser 200 px without a message; minimize, restore
def test_other_window_stays_on_top()  # a third window over the chat: WindowFromPoint is that window
def test_emote_menu_side()            # Ctrl+E: a second tool window, touching the chat on the player's side,
                                      # same height; the side changes with the next message; still on top
                                      # after clicking the page and after picking an emote
def test_restart()                    # quit and start the app: attached again by the next message
def test_tray_and_quit()              # hidden to the tray the overlay stays; quit ends the process, exit code 0
def test_off_by_default()             # nothing listens on 38917
```

- [ ] **Step 2: Repeat `test_covers_the_chat` and `test_emote_menu_side` at 150%,** switching the scaling as the throwaway `scale.py` did, in a new Python process with a new app and browsers. Check that `GetDpiForWindow` of the overlay is 144.
- [ ] **Step 3: Run CI.** Fix what fails in the task that owns it. Expected: everything passes; screenshots of each case are uploaded.
- [ ] **Step 4: Look at the screenshots:** overlay and menu are readable, no border, nothing covered.
- [ ] **Step 5: Commit** `Test the overlay with real browsers`.

### Task 10: Release

**Files:** Modify `.github/workflows/userscript.yml`, `README.md`, `source/src/common/TrayFork.hpp` (patch 1, revision `"2"`); outside the repository, the weekly task `chatterino-tray-fix-updates`

- [ ] **Step 1: Add the release job to `userscript.yml`:** only on `tray`, after the browser tests; copies the script to the branch `userscript-release` (created if missing, contains only that file). It has `permissions: contents: write` and a checkout that keeps its credentials. On `twitch-userscript` it does everything, but pushes with `--dry-run`. It fails if the file differs from the released one and `@version` isn't higher. Test the comparison with `1.9.0` → `1.10.0` (higher), equal, and lower.
- [ ] **Step 2: Update `README.md`:** what it does, setup as in the spec's "Setup, once", turning off the official extension, **Allow User Scripts** in Edge, and what stage 1 doesn't do yet (points and pins need "Show Twitch's chat in this tab").
- [ ] **Step 3: Update the weekly task's text:** two patches, `scripts/test_overlay.py` and the unit tests are protected like `test_tray.py`, upstream tray support means dropping patch 1 only.
- [ ] **Step 4: Raise the revision in patch 1, export both patches, run `scripts/test_prepare.sh` and CI** from this branch. Expected: all jobs pass, `publish` skipped, and `userscript.yml` passes with its dry run.
- [ ] **Step 5: Whole-branch review,** then **stop and ask the owner** before merging into `tray`: that push publishes the update to their Chatterino.
- [ ] **Step 6: After their yes:** merge, push, wait for both workflows, check that the release and the userscript link can be downloaded, delete the `spike/userscript` branch.
- [ ] **Step 7: Give the owner the list to try by hand:** setup, switching streams quickly, chat on the left with FFZ and 7TV on, the emote menu, 150% and mixed scaling if they have it.
