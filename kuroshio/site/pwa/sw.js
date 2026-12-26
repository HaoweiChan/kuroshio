// The fallback is part of the worker itself. Never store account pages or reports.
self.addEventListener("install", event => event.waitUntil(self.skipWaiting()));
self.addEventListener("activate", event => event.waitUntil(self.clients.claim()));
self.addEventListener("fetch", event => {
  const request = event.request;
  if (request.method !== "GET" || request.mode !== "navigate" ||
      !request.url.startsWith(self.registration.scope)) return;
  event.respondWith(fetch(request, {cache: "no-store"}).catch(() => {
    const zh = self.navigator.language.startsWith("zh");
    const title = zh ? "目前無法連線" : "Unable to connect";
    const note = zh ? "請確認網路與私人連線已開啟，再重新載入最新資料。" :
      "Check your internet and private connection, then reload to see current data.";
    return new Response(`<!doctype html><html lang="${zh ? "zh-Hant" : "en"}">
      <meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
      <title>Kuroshio</title>
      <style>body{background:#111214;color:#f5f6f7;margin:0;display:grid;place-items:center;
      min-height:100vh;font:17px/1.6 system-ui}main{max-width:25em;padding:28px}b{color:#67e0b5}
      h1{font-size:28px;margin-bottom:8px}p{color:#caced5}button{border:0;border-radius:10px;
      color:#111214;background:#67e0b5;padding:12px 24px;font:bold 16px system-ui}</style>
      <main><b>Kuroshio</b><h1>${title}</h1><p>${note}</p>
      <button onclick="location.reload()">${zh ? "重新載入" : "Reload"}</button></main></html>`,
      {status: 503, headers: {"Content-Type": "text/html; charset=utf-8","Cache-Control": "no-store"}});
  }));
});
