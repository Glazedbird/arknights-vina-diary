const panel = document.querySelector("#detail");
const path = panel ? "/posts/" + panel.dataset.id : "";
const revision = panel ? Number(panel.dataset.revision) : 0;
function bind(selector, event, handler) {
  const element = document.querySelector(selector);
  if (!element) return;
  element.addEventListener(event, async (e) => {
    e.preventDefault();
    const btn = element.matches("button")
      ? element
      : element.querySelector("button");
    btn.disabled = true;
    try {
      await handler(element);
    } catch (err) {
      const notice = document.querySelector("#notice");
      notice.textContent = err.message;
      notice.hidden = false;
    } finally {
      btn.disabled = false;
    }
  });
}
async function send(url, data, method = "POST") {
  const r = await fetch(url, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  const v = await r.json();
  if (!r.ok)
    throw Error(
      typeof v.detail === "string" ? v.detail : "输入有误，请检查后重试",
    );
  return v;
}
async function sendOnce(url, data, el) {
  const storageKey = "arkpicture.pending." + location.pathname + "." + el.id;
  const value = JSON.stringify(data);
  let pending = JSON.parse(sessionStorage.getItem(storageKey) || "null");
  if (pending?.value !== value) {
    pending = { value, key: crypto.randomUUID() };
    sessionStorage.setItem(storageKey, JSON.stringify(pending));
  }
  const result = await send(url, { ...data, key: pending.key });
  sessionStorage.removeItem(storageKey);
  return result;
}
bind("#compose", "submit", async (el) => {
  const theme = document.querySelector("#theme").value;
  const result = await sendOnce("/posts", { theme }, el);
  location.href = "/posts/" + result.post_id;
});
bind("#chat", "submit", async (el) => {
  const text = document.querySelector("#text").value;
  await sendOnce(path + "/messages", { text }, el);
  location.reload();
});
bind("#publish", "click", async () => {
  await send(path + "/publish", { revision });
  location.reload();
});
bind("#redraw", "click", async (el) => {
  await sendOnce(path + "/redraw", { revision }, el);
  location.reload();
});
bind("#edit", "submit", async (el) => {
  await send(
    path + "/draft",
    { revision, changes: Object.fromEntries(new FormData(el)) },
    "PATCH",
  );
  location.reload();
});
document.querySelectorAll("[data-retry]").forEach((el) =>
  bind('[data-retry="' + el.dataset.retry + '"]', "click", async () => {
    await send("/jobs/" + el.dataset.retry + "/retry", {});
    location.reload();
  }),
);
const pending = [...document.querySelectorAll("[data-job]")].filter(
  (x) => x.dataset.state !== "failed",
);
if (pending.length)
  setInterval(async () => {
    for (const node of pending) {
      try {
        const j = await (await fetch("/jobs/" + node.dataset.job)).json();
        if (["done", "failed"].includes(j.status)) {
          if (!document.querySelector("#text")?.value) location.reload();
          return;
        }
        node.textContent =
          ({ story: "构思故事", draw: "绘制插画", reply: "维娜正在回复" }[
            j.stage
          ] || j.stage) +
          " · " +
          (j.status === "queued" ? "排队中" : "进行中");
      } catch {}
    }
  }, 1800);
