import type { Router } from "vue-router";

// A notification opens /hassio/ingress/<slug>/<page> in Home Assistant. Home Assistant
// loads Printy at its root, but recent versions hand the "/<page>" tail over by message
// to a page that asks for it ("home-assistant/subscribe-properties"). Older versions
// never answer: Printy then stays on the planning, as before.
export function followHomeAssistantRoute(router: Router) {
  if (window.parent === window) return;
  let last = "";
  window.addEventListener("message", (event) => {
    if (event.source !== window.parent) return;
    const data = event.data as { type?: string; route?: { path?: unknown } } | null;
    if (data?.type !== "home-assistant/properties") return;
    const path = typeof data.route?.path === "string" ? data.route.path : "";
    if (path === last) return;
    last = path;
    // only a known page: anything else leaves Printy where it is
    if (!path || path === "/") return;
    const target = router.resolve(path);
    if (target.matched.length && target.name !== "planning") router.replace(target.fullPath);
  });
  window.parent.postMessage({ type: "home-assistant/subscribe-properties" }, "*");
}
