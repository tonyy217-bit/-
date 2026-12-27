// KILL SWITCH 2026-12-27: former COOP/COEP service worker broke site-wide CDN styles because its scope covered the whole site. This version adds NO headers, clears all caches and unregisters itself. Chess hints use xqwizard, which needs no isolation.
self.addEventListener('install',function(e){self.skipWaiting();});
self.addEventListener('activate',function(e){e.waitUntil((async function(){try{var keys=await caches.keys();await Promise.all(keys.map(function(k){return caches.delete(k);}));}catch(err){}try{await self.clients.claim();}catch(err){}try{await self.registration.unregister();}catch(err){}})());});
// No fetch handler: requests pass through untouched, no COOP/COEP/CORP headers.
