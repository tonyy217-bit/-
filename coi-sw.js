// Cross-origin isolation + Pikafish cache.
self.addEventListener('install',function(e){self.skipWaiting();});
self.addEventListener('activate',function(e){e.waitUntil(self.clients.claim());});
function withHeaders(resp){if(resp.status===0)return resp;var h=new Headers(resp.headers);
 h.set('Cross-Origin-Opener-Policy','same-origin');
 h.set('Cross-Origin-Embedder-Policy','require-corp');
 h.set('Cross-Origin-Resource-Policy','cross-origin');
 return new Response(resp.body,{status:resp.status,statusText:resp.statusText,headers:h});}
self.addEventListener('fetch',function(e){var url=new URL(e.request.url);
 if(e.request.method!=='GET'||url.origin!==self.location.origin)return;
 if(e.request.cache==='only-if-cached'&&e.request.mode!=='same-origin')return;
 if(url.pathname.indexOf('/pikafish/')>=0){
  e.respondWith(caches.open('pikafish-v1').then(function(cache){
   return cache.match(e.request).then(function(hit){
    if(hit)return withHeaders(hit);
    return fetch(e.request).then(function(resp){cache.put(e.request,resp.clone());return withHeaders(resp);});});}));
 }else{
  e.respondWith(fetch(e.request).then(withHeaders));
 }});
