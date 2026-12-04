// Minimal Habernthal HomeOS Service Worker
// Enables Android Chrome WebAPK install + OS "Share -> Habernthal" Share Target
// while always fetching live data from habernthal.local without stale caching.

self.addEventListener("install", (event) => {
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener("fetch", (event) => {
  // Always let POST/non-GET (like /share and /api/notes/voice) pass directly to the network
  if (event.request.method !== "GET") return;
  event.respondWith(fetch(event.request));
});
