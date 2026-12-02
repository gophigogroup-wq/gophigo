from fastapi.responses import JSONResponse, Response

@app.get("/manifest.json")
def pwa_manifest():
    return JSONResponse(
        content={
            "name": "Gophigo Store",
            "short_name": "Gophigo",
            "description": "Books, Music, Movies, Newspapers, Hotels & Bus Tickets across Tanzania.",
            "start_url": "/",
            "display": "standalone",
            "background_color": "#2c3e50",
            "theme_color": "#2c3e50",
            "orientation": "portrait",
            "icons": [
                {
                    "src": "https://ui-avatars.com/api/?name=G&background=2c3e50&color=f1c40f&size=192&bold=true&format=png",
                    "sizes": "192x192",
                    "type": "image/png",
                    "purpose": "any maskable",
                },
                {
                    "src": "https://ui-avatars.com/api/?name=G&background=2c3e50&color=f1c40f&size=512&bold=true&format=png",
                    "sizes": "512x512",
                    "type": "image/png",
                    "purpose": "any maskable",
                },
            ],
        },
        media_type="application/manifest+json",
    )


@app.get("/sw.js")
def pwa_service_worker():
    js_code = """
    self.addEventListener('install', (event) => {
        self.skipWaiting();
    });
    self.addEventListener('activate', (event) => {
        event.waitUntil(clients.claim());
    });
    self.addEventListener('fetch', (event) => {
        event.respondWith(fetch(event.request));
    });
    """
    return Response(content=js_code.strip(), media_type="application/javascript")
  
