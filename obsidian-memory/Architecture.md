---
title: Architecture — Static Client-Side Downloader
type: architecture
created: 2026-12-01
tags: [architecture, static-web, cors, mobile]
---

# Architecture

Related: [[00-Index]] | [[AdSense-and-ToS-Compliance]]

## Design Goals
1. **Zero Cloud / Backend Hosting Required**: Pure HTML5, CSS3, and vanilla ES6 JavaScript (`index.html`, `css/styles.css`, `js/app.js`). Can be opened directly via `file://` or served from any static host (e.g., GitHub Pages).
2. **PC & Mobile Compatible**: Mobile-first responsive CSS (`@media (min-width: 768px)`), collapsible hamburger navigation, touch-friendly buttons, and `playsInline` video preview.
3. **Local Memory**: Recent downloads are stored in `localStorage` (`pinsave_static_history_v1`) with one-click Obsidian `.md` note export.

## How Media Resolution Works Without a Backend
- **Direct CDN URLs (`i.pinimg.com`, `v.pinimg.com`)**: Automatically upgrades thumbnail paths (`/236x/`, `/474x/`, `/564x/`, `/736x/`, `/1200x/`) to `/originals/`.
- **Pin Page URLs (`pinterest.com/pin/...`)**: Browsers block direct cross-origin reads of `pinterest.com` HTML (CORS). The app supports:
  1. **Zero-Proxy Bookmarklet**: Runs in the user's own `pinterest.com` tab (same-origin), extracts the highest-res image/video, and opens `index.html?media=...`.
  2. **Configurable Public CORS Relays**: Optional `allorigins.win`, `corsproxy.io`, or a user-supplied relay prefix.
