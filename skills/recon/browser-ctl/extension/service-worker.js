// ARTEX Browser Bridge: relay chrome.debugger CDP to the local browser-ctl bridge.
// The extension never exposes --remote-debugging-port; Chrome is controlled through
// the extension's debugger permission instead.

const PROTOCOL_VERSION = 1;
const BRIDGE_PATH = "/artex-browser-bridge/v1";
const BRIDGE_PORTS = [47821, 47822, 47823, 47824];
const PROBE_TIMEOUT_MS = 1000;
const RECONNECT_MS = 1500;
const KEEPALIVE = "artex-browser-bridge-keepalive";

let socket = null;
let connectedPort = 0;
let reconnectTimer = null;
let helloDone = false;
let connecting = false;
const attached = new Set();

function log(...args) {
  console.log("[artex-bridge]", ...args);
}

function send(message) {
  if (!socket || socket.readyState !== WebSocket.OPEN) return;
  socket.send(JSON.stringify(message));
}

async function probe(port) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), PROBE_TIMEOUT_MS);
  try {
    const response = await fetch(`http://127.0.0.1:${port}${BRIDGE_PATH}/ping`, {
      cache: "no-store",
      credentials: "omit",
      signal: controller.signal,
    });
    if (!response.ok) return null;
    const body = await response.json();
    return body && body.app === "artex-browser-ctl" ? body : null;
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

function scheduleReconnect() {
  if (reconnectTimer) return;
  reconnectTimer = setTimeout(() => {
    reconnectTimer = null;
    void connectAll();
  }, RECONNECT_MS);
}

async function connect(port) {
  const server = await probe(port);
  if (!server) return false;
  return await new Promise((resolve) => {
    let settled = false;
    let ws;
    try {
      ws = new WebSocket(`ws://127.0.0.1:${port}${BRIDGE_PATH}`);
    } catch {
      resolve(false);
      return;
    }
    socket = ws;
    connectedPort = port;
    const connectTimer = setTimeout(() => {
      if (settled) return;
      settled = true;
      try {
        ws.close();
      } catch {
        // ignore
      }
      if (socket === ws) socket = null;
      resolve(false);
    }, 3000);
    ws.addEventListener("open", () => {
      clearTimeout(connectTimer);
      helloDone = false;
      send({
        type: "hello",
        protocolVersion: PROTOCOL_VERSION,
        extensionVersion: chrome.runtime.getManifest().version,
        app: "artex-browser-ctl",
      });
      log("connected", port);
      if (!settled) {
        settled = true;
        resolve(true);
      }
    });
    ws.addEventListener("message", (event) => {
      void handleMessage(event.data);
    });
    ws.addEventListener("close", () => {
      clearTimeout(connectTimer);
      log("closed", port);
      if (socket === ws) socket = null;
      connectedPort = 0;
      helloDone = false;
      if (!settled) {
        settled = true;
        resolve(false);
      }
      scheduleReconnect();
    });
    ws.addEventListener("error", () => {
      clearTimeout(connectTimer);
      if (socket === ws) socket = null;
      if (!settled) {
        settled = true;
        resolve(false);
      }
    });
  });
}

async function connectAll() {
  if (socket && socket.readyState === WebSocket.OPEN) return;
  if (connecting) return;
  connecting = true;
  try {
    for (const port of BRIDGE_PORTS) {
      if (await connect(port)) return;
    }
    scheduleReconnect();
  } finally {
    connecting = false;
  }
}

async function tabsList() {
  const tabs = await chrome.tabs.query({});
  return tabs.filter((tab) => typeof tab.id === "number").map((tab) => ({
    tabId: tab.id,
    windowId: tab.windowId,
    url: tab.url || tab.pendingUrl || "",
    title: tab.title || "",
    active: tab.active === true,
    status: tab.status || "",
  }));
}

async function activateTab(tabId) {
  const tab = await chrome.tabs.get(tabId);
  await chrome.tabs.update(tabId, { active: true });
  if (typeof tab.windowId === "number") {
    await chrome.windows.update(tab.windowId, { focused: true });
  }
  return { tabId, windowId: tab.windowId, url: tab.url || "" };
}

// 只在真的需要 CDP 时才 attach：读页面走 scripting，attach 越少越不显眼。
async function ensureAttached(tabId) {
  if (attached.has(tabId)) return;
  try {
    await chrome.debugger.attach({ tabId }, "1.3");
  } catch (error) {
    const text = error instanceof Error ? error.message : String(error);
    if (!/already attached/i.test(text)) throw error;
  }
  attached.add(tabId);
}

// 页面状态：MAIN world 的固定函数，不用 eval，因此不受页面 CSP 影响。
async function pageProbe(tabId) {
  const [injection] = await chrome.scripting.executeScript({
    target: { tabId },
    world: "MAIN",
    func: () => {
      const q = (s) => { try { return document.querySelector(s); } catch (e) { return null; } };
      const token = (q('input[name="cf-turnstile-response"]')
                  || q('textarea[name="cf-turnstile-response"]') || {}).value || "";
      return {
        url: location.href,
        title: document.title,
        text: (document.body ? document.body.innerText : "").slice(0, 4000),
        token: token,
        visibility: document.visibilityState,
        focused: (typeof document.hasFocus === "function") ? document.hasFocus() : false,
        screen: { x: window.screenX || 0, y: window.screenY || 0,
                  ow: window.outerWidth || 0, oh: window.outerHeight || 0,
                  iw: window.innerWidth || 0, ih: window.innerHeight || 0 },
        turnstile_hint: !!q('script[src*="challenges.cloudflare.com"], #clerk-captcha, .cf-turnstile, [data-sitekey]'),
      };
    },
  });
  return (injection && injection.result) || {};
}

async function dispatch(method, params) {
  const tabId = params.tabId;
  switch (method) {
    case "probe":
      return await pageProbe(tabId);
    case "eval": {
      if (!params.expression) throw new Error("eval.expression is required");
      await ensureAttached(tabId);
      const evaluated = await chrome.debugger.sendCommand({ tabId }, "Runtime.evaluate", {
        expression: params.expression,
        returnByValue: true,
        awaitPromise: true,
        userGesture: true,
      });
      return { value: evaluated && evaluated.result ? evaluated.result.value : null };
    }
    case "screenshot": {
      await ensureAttached(tabId);
      return await chrome.debugger.sendCommand({ tabId }, "Page.captureScreenshot",
                                               { format: "png" });
    }
    case "tabs.list":
      return await tabsList();
    case "tabs.create":
      return await chrome.tabs.create({
        url: params.url || "about:blank",
        active: params.active !== false,
      });
    case "tabs.activate":
      return await activateTab(tabId);
    case "tabs.close":
      await chrome.tabs.remove(tabId);
      return {};
    case "attach":
      await ensureAttached(tabId);
      return {};
    case "detach":
      await chrome.debugger.detach({ tabId }).catch(() => undefined);
      attached.delete(tabId);
      return {};
    case "send": {
      if (!params.method) throw new Error("send.method is required");
      const target = params.sessionId
        ? { tabId, sessionId: params.sessionId }
        : { tabId };
      return await chrome.debugger.sendCommand(target, params.method, params.params || {});
    }
    default:
      throw new Error(`unknown bridge method: ${method}`);
  }
}

async function handleMessage(raw) {
  let message;
  try {
    message = JSON.parse(typeof raw === "string" ? raw : "");
  } catch {
    return;
  }
  if (!message || typeof message !== "object") return;
  log("message", message.type, message.method || message.id);
  if (message.type === "welcome") {
    helloDone = true;
    return;
  }
  if (message.type === "ping") {
    send({ type: "pong" });
    return;
  }
  if (message.type !== "request" || typeof message.id !== "number") return;
  try {
    const result = await dispatch(message.method, message.params || {});
    send({ type: "response", id: message.id, result: result ?? {} });
  } catch (error) {
    send({
      type: "response",
      id: message.id,
      error: { message: error instanceof Error ? error.message : String(error) },
    });
  }
}

chrome.debugger.onEvent.addListener((source, method, params) => {
  send({
    type: "event",
    tabId: source.tabId,
    sessionId: source.sessionId,
    method,
    params: params || {},
  });
});

chrome.debugger.onDetach.addListener((source, reason) => {
  if (typeof source.tabId === "number") attached.delete(source.tabId);
  send({ type: "event", tabId: source.tabId, method: "detached", params: { reason } });
});

chrome.alarms.create(KEEPALIVE, { periodInMinutes: 0.5 });
chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === KEEPALIVE) void connectAll();
});
chrome.runtime.onStartup.addListener(() => void connectAll());
chrome.runtime.onInstalled.addListener(() => void connectAll());
// 用户一有动作就重连：MV3 worker 会被回收，等 30 秒的 alarm 太慢。
chrome.tabs.onUpdated.addListener(() => void connectAll());
chrome.tabs.onActivated.addListener(() => void connectAll());

void connectAll();
