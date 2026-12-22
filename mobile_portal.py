"""Mobile entry assets. Deliberately no service worker or offline CRM storage."""

ASSETS = {
    "/osk.webmanifest": ("osk.webmanifest", "application/manifest+json"),
    "/osk-mobile.css": ("osk-mobile.css", "text/css"),
    "/assets/osk-app-192.png": ("assets/osk-app-192.png", "image/png"),
    "/assets/osk-app-512.png": ("assets/osk-app-512.png", "image/png"),
    "/assets/osk-maskable-512.png": ("assets/osk-maskable-512.png", "image/png"),
    "/assets/osk-touch-180.png": ("assets/osk-touch-180.png", "image/png"),
}

HEAD = (
    '<meta name="theme-color" content="#062653">'
    '<meta name="apple-mobile-web-app-capable" content="yes">'
    '<meta name="apple-mobile-web-app-status-bar-style" content="default">'
    '<meta name="apple-mobile-web-app-title" content="ОСК">'
    '<link rel="apple-touch-icon" sizes="180x180" href="/assets/osk-touch-180.png?v=2">'
    '<link rel="manifest" href="/osk.webmanifest">'
    '<link rel="stylesheet" href="/osk-mobile.css">'
)


def add_mobile_head(html: str) -> str:
    """Add mobile-only layout assets to the original document, without a new route."""
    if '</head>' in html:
        return html.replace('</head>', HEAD + '</head>', 1)
    return html
