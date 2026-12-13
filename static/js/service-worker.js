self.addEventListener("push", event => {
  let data = {};
  try { data = event.data ? event.data.json() : {}; } catch (_) {}
  const title = data.title || "PlantCare reminder";
  const options = {
    body: data.body || "One of your plants needs care today.",
    icon: "/static/img/plantcare-icon.png",
    badge: "/static/img/plantcare-icon.png",
    data: { url: data.url || "/reminders" },
    tag: "plantcare-care-reminder",
    renotify: true
  };
  event.waitUntil(self.registration.showNotification(title, options));
});
self.addEventListener("notificationclick", event => {
  event.notification.close();
  const target = event.notification.data && event.notification.data.url ? event.notification.data.url : "/reminders";
  event.waitUntil(clients.matchAll({ type: "window", includeUncontrolled: true }).then(list => {
    for (const client of list) {
      if ("focus" in client) { client.navigate(target); return client.focus(); }
    }
    return clients.openWindow(target);
  }));
});
