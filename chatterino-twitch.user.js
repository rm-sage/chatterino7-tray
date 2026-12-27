// ==UserScript==
// @name         Chatterino for Twitch
// @namespace    https://github.com/rm-sage/chatterino7-tray
// @version      1.0.0
// @description  Tells Chatterino on this computer which Twitch chat is open and where, so that it can show its own chat there
// @homepageURL  https://github.com/rm-sage/chatterino7-tray
// @downloadURL  https://raw.githubusercontent.com/rm-sage/chatterino7-tray/userscript-release/chatterino-twitch.user.js
// @updateURL    https://raw.githubusercontent.com/rm-sage/chatterino7-tray/userscript-release/chatterino-twitch.user.js
// @match        https://www.twitch.tv/*
// @noframes
// @inject-into  content
// @sandbox      DOM
// @connect      127.0.0.1
// @grant        GM_xmlhttpRequest
// @grant        GM_setValue
// @grant        GM_getValue
// @grant        GM_registerMenuCommand
// ==/UserScript==

(() => {
  'use strict';

  // Other websites can embed Twitch's chat
  if (window.top !== window) {
    return;
  }

  // ---------------------------------------------------------------- Page

  // The first visible match counts. Never just `.chat-shell`: an add-on of FFZ
  // puts that class on the body.
  const CHAT = [
    '.right-column .chat-shell',
    '.channel-root__right-column',
    'section[data-test-selector="chat-room-component-layout"]',
  ];
  // It has no width of its own, the chat sticks out of it
  const COLUMN = '.right-column';
  const PLAYER = [
    '.persistent-player',
    '.video-player__container',
    '.channel-root__player',
  ];
  // These can be over the chat without being in the way
  const IGNORED = `.ffz__tooltip, #seventv-tooltip-container,
    .tw-tooltip-wrapper, [role="tooltip"], .celebration__overlay`;
  // Menus that are a part of the column
  const MENUS = `[role="dialog"], [data-a-target="emote-picker"],
    .ffz--emote-picker, .viewer-card, .chat-settings__popover,
    [data-a-target="chat-settings-balloon"], .reward-center__content,
    #community-tab-content`;
  // Twitch's own pages
  const RESERVED = new Set(`_deck activate annual-recap bits bits-checkout claim
    directory dj-program dj-signup downloads drops email-unsubscribe embed event
    friends gl inventory jobs messages moderator p partner payments popout prime
    privacy products redeem search settings store stream subs subscriptions
    turbo unsubscribe videos wallet`.split(/\s+/));

  const MIN_CHAT_SIZE = 100;

  function isVisible(element) {
    const {width, height} = element.getBoundingClientRect();
    return width > 0 && height > 0 &&
        element.checkVisibility({visibilityProperty: true});
  }

  /** A collapsed chat can keep its size outside of the window */
  function isUsableChat(element) {
    const {left, top, right, bottom} = element.getBoundingClientRect();
    return isVisible(element) &&
        Math.min(right, innerWidth) - Math.max(left, 0) >= MIN_CHAT_SIZE &&
        Math.min(bottom, innerHeight) - Math.max(top, 0) >= MIN_CHAT_SIZE;
  }

  function find(selectors, fits = isVisible) {
    for (const selector of selectors) {
      for (const element of document.querySelectorAll(selector)) {
        if (fits(element)) {
          return element;
        }
      }
    }
    return null;
  }

  /** The name in the address, or null if it isn't a channel's page */
  function channelInAddress() {
    const name = /^\/(\w{1,25})\/?$/.exec(location.pathname)?.[1].toLowerCase();
    return name && !RESERVED.has(name) ? name : null;
  }

  /** The side of the chat that the player is on */
  function sideOfPlayer(chat, player) {
    const c = chat.getBoundingClientRect();
    if (!player) {
      return (c.left + c.right) / 2 < innerWidth / 2 ? 'right' : 'left';
    }
    const p = player.getBoundingClientRect();
    // The player scrolls with the page and the chat doesn't, so its height
    // only matters in the portrait layout. In windows under 920 px, a narrow
    // chat lies over one side of the player.
    const overlap = Math.min(c.right, p.right) - Math.max(c.left, p.left);
    if (overlap >= c.width / 2 && c.width >= p.width * 0.75) {
      return p.top + p.bottom < c.top + c.bottom ? 'above' : 'below';
    }
    return p.left + p.right < c.left + c.right ? 'left' : 'right';
  }

  /** Whether a menu or a window of the page is over the chat */
  function isCovered(chat, column) {
    const {left, top, right, bottom} = chat.getBoundingClientRect();
    const margin = 8;
    for (const i of [0, 1, 2]) {
      for (const j of [0, 1, 2, 3, 4]) {
        const x = left + margin + (right - left - 2 * margin) * i / 2;
        const y = top + margin + (bottom - top - 2 * margin) * j / 4;
        // Nothing if the point is outside of the window
        const first = document.elementsFromPoint(x, y)
            .find((element) => !element.closest(IGNORED));
        if (first && (!column.contains(first) || first.closest(MENUS))) {
          return true;
        }
      }
    }
    return [...column.querySelectorAll(MENUS)].some((menu) => {
      const m = menu.getBoundingClientRect();
      return m.left < right && m.right > left && m.top < bottom &&
          m.bottom > top && isVisible(menu);
    });
  }

  // --------------------------------------------------------------- State

  const PROTOCOL = 1;
  const TAB = crypto.randomUUID();
  /** How long a title that's just "Twitch" keeps the chat away */
  const TITLE_LIMIT = 5000;
  /** How long the chat has to be free before Chatterino comes back */
  const CLEAR_TIME = 250;

  /** Chosen in the menu, for as long as the page is open */
  let wantsTwitchChat = false;
  /** Between "Enter key" in the menu and its question */
  let isAboutToAsk = false;
  /** Between `pagehide` and `pageshow` */
  let isLeft = false;
  let lastName;
  let nameChangedAt;
  /** When the chat was first seen without anything over it, null while covered */
  let clearSince = -Infinity;

  function isPageVisible() {
    return !isLeft && document.visibilityState === 'visible';
  }

  /** Everything that Chatterino needs to know, in the browser's own units */
  function describe({chat, column, player}, now) {
    const visible = isPageVisible();
    const name = channelInAddress();
    if (name !== lastName) {
      lastName = name;
      nameChangedAt = now;
    }
    const channel = chat ? name : null;

    let show = false;
    if (visible && channel) {
      clearSince = isCovered(chat, column) ? null : clearSince ?? now;
      // Such a title doesn't tell which tab is in front. If this tab is closed
      // again, its chat could stay over the next one. Twitch puts the number of
      // notifications in front.
      const title = document.title.replace(/^\(\d+\+?\)\s+/, '');
      const isTitleMissing = ['', 'Twitch'].includes(title) &&
          now - nameChangedAt < TITLE_LIMIT;
      show = !wantsTwitchChat && !isAboutToAsk &&
          !document.fullscreenElement && !isTitleMissing &&
          clearSince !== null && now - clearSince >= CLEAR_TIME;
    }

    const {x, y, width, height} = channel ? chat.getBoundingClientRect() :
                                            {x: 0, y: 0, width: 0, height: 0};
    const page = {width: innerWidth, height: innerHeight, dpr: devicePixelRatio};
    const isFirefox = typeof window.mozInnerScreenX === 'number';
    if (isFirefox) {
      page.screenX = window.mozInnerScreenX;
      page.screenY = window.mozInnerScreenY;
    }
    return {
      channel,
      visible,
      focused: document.hasFocus(),
      show,
      chat: {x, y, width, height},
      player: channel ? sideOfPlayer(chat, player) : 'left',
      page,
      window: {
        x: screenX,
        y: screenY,
        width: outerWidth,
        height: outerHeight,
        title: document.title,
      },
      browser: isFirefox ? 'firefox' : 'chromium',
    };
  }

  // ---------------------------------------------------------- Connection

  const PROBLEMS = {
    context: 'The Twitch userscript for Chatterino doesn\'t start, because ' +
        'the page could read its key. In Violentmonkey, open this script\'s ' +
        'settings and set "Injection mode" to "content".',
    key: 'Chatterino doesn\'t accept the userscript\'s key. If you have ' +
        'already entered a new one, reload this page. Otherwise, press "Copy ' +
        'key" in Chatterino\'s settings (General, Browser Integration), then ' +
        'choose "Enter key" in Violentmonkey\'s menu.',
    script: 'The Twitch userscript is older than Chatterino. Update it in ' +
        'Violentmonkey.',
    app: 'Chatterino is older than the Twitch userscript. Update Chatterino.',
  };
  const KEY_QUESTION = 'Paste the key for the Twitch userscript. "Copy key" in ' +
      'Chatterino\'s settings (General, Browser Integration) copies it. ' +
      'Later, you can use "Enter key" in Violentmonkey\'s menu.';

  /** Chatterino hides its chat after 6 seconds without a message */
  const REPEAT_INTERVAL = 2000;
  /** Violentmonkey's own time limit isn't reliable */
  const ANSWER_LIMIT = 3000;
  /** Until then, only one page asks for the key */
  const ASK_INTERVAL = 60000;
  /** A page that stays visible for this time wasn't left, closed or reloaded */
  const CANCEL_TIME = 2000;
  /** How long Chatterino has to hide its chat, which could cover the question */
  const HIDE_TIME = 250;

  let seq = 0;
  /** The last message that was sent: {text, at, visible} */
  let sent = null;
  /** The request that waits for its answer: {at, control} */
  let request = null;
  /** The next message is sent even if nothing changed */
  let mustRepeat = false;
  let cancelTimer = null;

  /** Says it once. `name` is where that is remembered */
  function tell(problem, name = 'problem', value = problem) {
    if (document.hidden || GM_getValue(name) === value) {
      return;
    }
    GM_setValue(name, value);
    alert(PROBLEMS[problem]);
  }

  function enterKey() {
    GM_setValue('askedAt', Date.now());
    let question = KEY_QUESTION;
    for (;;) {
      const answer = prompt(question);
      if (answer === null) {
        // Leaving the page or the tab can end the question as well. Then,
        // update() stops this timer.
        GM_setValue('askedAt', Date.now());
        cancelTimer = setTimeout(() => GM_setValue('wasAsked', true), CANCEL_TIME);
        return;
      }
      const connection = answer.replace(/[\s"'`“”„‘’]/g, '');
      if (/^\d{1,5}:[\w-]+$/.test(connection)) {
        GM_setValue('connection', connection);
        GM_setValue('refused', '');
        GM_setValue('problem', '');
        sent = null;
        update();
        return;
      }
      question = `That isn't the whole key. ${KEY_QUESTION}`;
    }
  }

  /** The question stops the page, so it can't tell Chatterino anything then */
  function enterKeyFromMenu() {
    if (isAboutToAsk) {
      return;
    }
    isAboutToAsk = true;
    update();
    setTimeout(() => {
      isAboutToAsk = false;
      enterKey();
    }, HIDE_TIME);
  }

  function handleAnswer({status, responseText}, connection) {
    if (status === 200) {
      if (GM_getValue('problem')) {
        GM_setValue('problem', '');
      }
    } else if (status === 401) {
      // It can have been replaced in the meantime
      if (GM_getValue('connection') === connection) {
        // Only stops the pages that use this one. A page from the browser's
        // history may not know the new one yet.
        tell('key', 'refused', connection);
      }
    } else if (status === 409) {
      const {protocol} = JSON.parse(responseText);
      tell(protocol > PROTOCOL ? 'script' : 'app');
    }
  }

  function giveUp() {
    const {control} = request;
    request = null;
    control.abort();
  }

  function send(state, connection) {
    const [port, key] = connection.split(':');
    const own = {at: performance.now(), control: null};
    const finish = (response) => {
      if (request !== own) {
        return;
      }
      request = null;
      schedule();
      if (response) {
        handleAnswer(response, connection);
      }
    };
    request = own;
    own.control = GM_xmlhttpRequest({
      method: 'POST',
      url: `http://127.0.0.1:${port}/v1/state`,
      headers: {'Content-Type': 'application/json', 'X-Chatterino-Key': key},
      data: JSON.stringify({protocol: PROTOCOL, tab: TAB, seq: ++seq, ...state}),
      anonymous: true,
      onload: finish,
      onerror: () => finish(),
    });
  }

  function sendIfNeeded(state, now) {
    const connection = GM_getValue('connection');
    if (!connection || GM_getValue('refused') === connection) {
      return;
    }
    // Coming and going don't wait for anything
    const isUrgent = state.visible !== sent?.visible;
    const text = JSON.stringify(state);
    if (!isUrgent && !mustRepeat && text === sent.text &&
        now - sent.at < REPEAT_INTERVAL) {
      return;
    }
    if (request && (isUrgent || now - request.at >= ANSWER_LIMIT)) {
      giveUp();
    }
    // The answer calls update(), which sends what is true by then
    if (!request) {
      mustRepeat = false;
      sent = {text, at: now, visible: state.visible};
      send(state, connection);
    }
  }

  // ------------------------------------------------------------- Changes

  /** Events can come many times per frame, for example in a busy chat */
  const MIN_UPDATE_INTERVAL = 50;
  /** For what no event reports: the address, a moved window, other menus */
  const CHECK_INTERVAL = 200;
  /** Chatterino wants a second message once the window has been still for 500 ms */
  const STILL_TIME = 600;

  let updateTimer = null;
  let updatedAt = -Infinity;
  let stillTimer = null;
  let lastPlace;
  let observed = [];

  const resizes = new ResizeObserver(schedule);
  const mutations = new MutationObserver(schedule);

  /** Twitch replaces its elements, so this is repeated with each update */
  function observe({chat, column, player}) {
    const title = document.querySelector('head > title');
    const elements = [chat, column, player, title];
    if (elements.every((element, i) => element === observed[i])) {
      return;
    }
    observed = elements;
    resizes.disconnect();
    mutations.disconnect();
    for (const element of [chat, column, player]) {
      if (element) {
        resizes.observe(element);
      }
    }
    if (column) {
      mutations.observe(column, {
        subtree: true, childList: true, attributeFilter: ['class', 'style'],
      });
    }
    if (title) {
      mutations.observe(title,
          {subtree: true, childList: true, characterData: true});
    }
  }

  function noticeMove() {
    const place = [screenX, screenY, outerWidth, outerHeight,
      window.mozInnerScreenX, window.mozInnerScreenY].join();
    if (lastPlace !== undefined && place !== lastPlace) {
      clearTimeout(stillTimer);
      stillTimer = setTimeout(() => {
        mustRepeat = true;
        update();
      }, STILL_TIME);
    }
    lastPlace = place;
  }

  function update() {
    clearTimeout(updateTimer);
    updateTimer = null;
    if (!isPageVisible()) {
      clearTimeout(cancelTimer);
    }
    // A hidden tab only says that it's hidden. Its timers hardly run.
    if (!isPageVisible() && !sent?.visible) {
      return;
    }
    const now = performance.now();
    updatedAt = now;

    const chat = find(CHAT, isUsableChat);
    const parts = {
      chat,
      column: chat?.closest(COLUMN) ?? chat,
      player: find(PLAYER),
    };
    observe(parts);
    noticeMove();
    const state = describe(parts, now);
    if (state.channel && state.visible && !isAboutToAsk &&
        !GM_getValue('connection') && !GM_getValue('wasAsked') &&
        // Also if the clock was set back
        Math.abs(Date.now() - GM_getValue('askedAt', 0)) >= ASK_INTERVAL) {
      enterKey();
      return;
    }
    sendIfNeeded(state, now);
  }

  function schedule() {
    updateTimer ??= setTimeout(update,
        Math.max(0, updatedAt + MIN_UPDATE_INTERVAL - performance.now()));
  }

  function registerSwitch() {
    GM_registerMenuCommand(
        wantsTwitchChat ? 'Show Chatterino in this tab' :
                          'Show Twitch\'s chat in this tab',
        () => {
          wantsTwitchChat = !wantsTwitchChat;
          registerSwitch();
          update();
        },
        {id: 'switch'});
  }

  // Otherwise, the page could read the key
  if (GM_info.injectInto !== 'content') {
    tell('context');
    return;
  }

  registerSwitch();
  GM_registerMenuCommand('Enter key', enterKeyFromMenu, {id: 'key'});

  for (const event of ['scroll', 'resize', 'transitionend', 'fullscreenchange']) {
    window.addEventListener(event, schedule, {capture: true, passive: true});
  }
  document.addEventListener('visibilitychange', update);
  window.addEventListener('pagehide', () => {
    isLeft = true;
    update();
  });
  window.addEventListener('pageshow', () => {
    isLeft = false;
    update();
  });
  setInterval(update, CHECK_INTERVAL);
  update();
})();
