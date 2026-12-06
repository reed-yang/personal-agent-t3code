// Shared chrome for the phone screens: status bar, thread header, composer
// and line icons. Each screen sets data-title and data-subtitle on <body>
// and writes <i data-i="name"></i> wherever an icon goes.

const ICONS = {
  back: '<svg width="11" height="19" viewBox="0 0 11 19"><path d="M9.3 1.6 1.9 9.5l7.4 7.9" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  terminal: '<svg width="30" height="23" viewBox="0 0 30 23"><rect x="1" y="1" width="28" height="21" rx="4.2" fill="none" stroke="currentColor" stroke-width="2"/><path d="m6.6 6.4 3.4 2.6-3.4 2.6M12 11.8h5.6" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  route: '<svg width="24" height="27" viewBox="0 0 24 27"><circle cx="5.4" cy="5" r="3.4" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="18.6" cy="22" r="3.4" fill="none" stroke="currentColor" stroke-width="2"/><path d="M5.4 8.4c0 4.6 2.4 5.6 6.6 6.4 4.4.8 6.6 1.6 6.6 3.8" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>',
  folder: '<svg width="30" height="23" viewBox="0 0 30 23"><path d="M1.5 5.2A3.2 3.2 0 0 1 4.7 2h6.1c.9 0 1.5.3 2.1.9l1.6 1.7h10.8a3.2 3.2 0 0 1 3.2 3.2v11A3.2 3.2 0 0 1 25.3 22H4.7a3.2 3.2 0 0 1-3.2-3.2Z" fill="none" stroke="currentColor" stroke-width="2"/><path d="M1.6 8.6h26.9" stroke="currentColor" stroke-width="2"/></svg>',
  hammer: '<svg width="13" height="13" viewBox="0 0 16 16"><path d="m8.6 5.8-6.4 6.5a1.2 1.2 0 0 0 1.7 1.7l6.4-6.5" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round"/><path d="M6.9 4.1 9.3 1.7c1.3-.6 2.6-.4 3.7.6l-1.5.3 2.4 2.4.7-.3 1 1-2.2 2.2-1-1 .2-.8-1.3-1.2-1.2 1.2" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round"/></svg>',
  bubble: '<svg width="13" height="13" viewBox="0 0 16 16"><path d="M3.4 2.6h9.2a2 2 0 0 1 2 2v5.1a2 2 0 0 1-2 2H7.5l-3.2 2.6c-.4.3-.8.1-.8-.4v-2.2h-.1a2 2 0 0 1-2-2V4.6a2 2 0 0 1 2-2Z" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round"/></svg>',
  chevRight: '<svg width="9" height="15" viewBox="0 0 9 15"><path d="m1.6 1.6 5.8 5.9-5.8 5.9" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  chevDown: '<svg width="12" height="8" viewBox="0 0 12 8"><path d="m1.4 1.6 4.6 4.6 4.6-4.6" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  chevDownBold: '<svg width="13" height="8" viewBox="0 0 13 8"><path d="m1.5 1.6 5 4.8 5-4.8" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  copy: '<svg width="11.5" height="13" viewBox="0 0 14 16"><path d="M4.6 3.9V2.3c0-.7.5-1.2 1.2-1.2h3.8l3 3v6.6c0 .7-.5 1.2-1.2 1.2h-1.7" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linejoin="round"/><path d="M2.3 4.4h3.8l3 3v6.3c0 .7-.5 1.2-1.2 1.2H2.3c-.7 0-1.2-.5-1.2-1.2V5.6c0-.7.5-1.2 1.2-1.2Z" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linejoin="round"/></svg>',
  fork: '<svg width="12.5" height="12.5" viewBox="0 0 15 15"><circle cx="3" cy="2.6" r="1.6" fill="none" stroke="currentColor" stroke-width="1.2"/><circle cx="3" cy="12.4" r="1.6" fill="none" stroke="currentColor" stroke-width="1.2"/><circle cx="12" cy="2.6" r="1.6" fill="none" stroke="currentColor" stroke-width="1.2"/><path d="M3 4.2v6.6M4.6 12.4h5.6c1 0 1.8-.8 1.8-1.8V6.4M9.9 8.3 12 6.2l2.1 2.1" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  plus: '<svg width="16" height="16" viewBox="0 0 16 16"><path d="M8 1.2v13.6M1.2 8h13.6" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"/></svg>',
  mic: '<svg width="14" height="21" viewBox="0 0 14 21"><rect x="3.9" y="1" width="6.2" height="11.6" rx="3.1" fill="none" stroke="currentColor" stroke-width="1.7"/><path d="M1.2 9.4a5.8 5.8 0 0 0 11.6 0M7 15.4v4.4" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/></svg>',
  arrowUp: '<svg width="14" height="16" viewBox="0 0 14 16"><path d="M7 14.6V1.8M1.8 7 7 1.8 12.2 7" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  stop: '<svg width="12" height="12" viewBox="0 0 12 12"><rect x="0.5" y="0.5" width="11" height="11" rx="2.4" fill="currentColor"/></svg>',
  signal: '<svg width="19" height="12" viewBox="0 0 19 12"><rect x="0" y="8" width="3.2" height="4" rx="0.9" fill="#fff"/><rect x="5.2" y="5.6" width="3.2" height="6.4" rx="0.9" fill="#fff"/><rect x="10.4" y="3" width="3.2" height="9" rx="0.9" fill="#fff"/><rect x="15.6" y="0" width="3.2" height="12" rx="0.9" fill="#fff" opacity="0.35"/></svg>',
  wifi: '<svg width="17" height="12" viewBox="0 0 17 12"><path d="M8.5 2.3c2.4 0 4.6.9 6.3 2.5l1.2-1.3A10.8 10.8 0 0 0 8.5.5 10.8 10.8 0 0 0 1 3.5l1.2 1.3a9 9 0 0 1 6.3-2.5Z" fill="#fff"/><path d="M8.5 5.6c1.5 0 2.8.5 3.9 1.5l1.2-1.3a7.4 7.4 0 0 0-10.2 0l1.2 1.3c1-1 2.4-1.5 3.9-1.5Z" fill="#fff"/><path d="M8.5 8.9c.7 0 1.2.3 1.6.7L8.5 11.4 6.9 9.6c.4-.4 1-.7 1.6-.7Z" fill="#fff"/></svg>',
  battery: '<svg width="28" height="13" viewBox="0 0 28 13"><rect x="0.6" y="0.6" width="23.8" height="11.8" rx="3.6" fill="none" stroke="#fff" stroke-opacity="0.4" stroke-width="1.1"/><rect x="2.3" y="2.3" width="16.6" height="8.4" rx="2" fill="#fff"/><path d="M25.8 4.4c.9.3 1.4 1.1 1.4 2.1s-.5 1.8-1.4 2.1Z" fill="#fff" fill-opacity="0.45"/></svg>',
};

function icon(name) {
  const svg = ICONS[name];
  if (!svg) throw new Error(`unknown icon ${name}`);
  return svg;
}

function buildChrome() {
  const body = document.body;
  const nav = document.createElement("header");
  nav.className = "nav";
  nav.innerHTML = `
    <div class="sb-time">9:41</div>
    <div class="sb-icons">${icon("signal")}${icon("wifi")}${icon("battery")}</div>
    <div class="glass back">${icon("back")}</div>
    <div class="titles">
      <div class="title"></div>
      <div class="subtitle"></div>
    </div>
    <div class="glass actions">${icon("terminal")}${icon("route")}${icon("folder")}</div>`;
  nav.querySelector(".title").textContent = body.dataset.title ?? "";
  nav.querySelector(".subtitle").textContent = body.dataset.subtitle ?? "";
  body.prepend(nav);

  if (body.classList.contains("with-composer")) {
    const composer = document.createElement("div");
    composer.className = "composer";
    composer.innerHTML = `
      <span class="plus">${icon("plus")}</span>
      <span class="placeholder">Ask anything</span>
      <span class="model"><span class="model-dot"></span>${icon("chevDown")}</span>
      <span class="mic">${icon("mic")}</span>
      <span class="send">${icon("arrowUp")}</span>`;
    body.append(composer);
  }

  for (const slot of document.querySelectorAll("i[data-i]")) {
    slot.outerHTML = icon(slot.dataset.i);
  }
}

buildChrome();
