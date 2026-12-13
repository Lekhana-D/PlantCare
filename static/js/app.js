document.addEventListener("DOMContentLoaded", () => {
  const toggle = document.getElementById("menuToggle");
  const nav = document.getElementById("navLinks");
  if (toggle && nav) toggle.addEventListener("click", () => nav.classList.toggle("open"));

  const enable = document.getElementById("enableNotifications");
  if (enable) enable.addEventListener("click", async () => {
    const status = document.getElementById("pushStatus");
    const say = (message) => { if (status) status.textContent = message; else alert(message); };
    try {
      if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) {
        say("This browser does not support background push notifications."); return;
      }
      if (!window.isSecureContext) {
        say("Push notifications require HTTPS. For local testing, use http://127.0.0.1:5000."); return;
      }
      const permission = await Notification.requestPermission();
      if (permission !== "granted") { say("Notification permission was not granted. Enable it in browser site settings and try again."); return; }
      const keyResponse = await fetch("/api/push/public-key");
      const keyData = await keyResponse.json();
      if (!keyResponse.ok) throw new Error(keyData.error || "Push keys are not configured.");
      const registration = await navigator.serviceWorker.register("/service-worker.js");
      await navigator.serviceWorker.ready;
      let subscription = await registration.pushManager.getSubscription();
      if (!subscription) {
        const padding = "=".repeat((4 - keyData.publicKey.length % 4) % 4);
        const raw = atob((keyData.publicKey + padding).replace(/-/g, "+").replace(/_/g, "/"));
        const key = Uint8Array.from(raw, c => c.charCodeAt(0));
        subscription = await registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key });
      }
      const response = await fetch("/api/push/subscribe", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(subscription.toJSON())
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "Could not save this browser subscription.");
      say("Background notifications are enabled for this browser.");
    } catch (error) { say(error.message || "Could not enable notifications. Check the setup guide."); }
  });

  // Lightweight in-page fallback: checks due reminders while the Reminders page is open.
  if (window.PLANTCARE_REMINDERS && "Notification" in window && Notification.permission === "granted") {
    fetch("/api/reminders").then(r => r.json()).then(items => {
      const today = new Date().toISOString().slice(0,10);
      items.filter(x => x.due <= today).forEach(x => {
        const key = `plantcare-notified-${x.id}-${x.due}`;
        if (!sessionStorage.getItem(key)) {
          new Notification(`${x.kind} reminder`, { body: `It's time to care for ${x.plant}.` });
          sessionStorage.setItem(key, "1");
        }
      });
    }).catch(() => {});
  }
});
