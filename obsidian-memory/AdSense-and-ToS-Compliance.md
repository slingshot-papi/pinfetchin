---
title: AdSense & Terms of Service Compliance
type: compliance
created: 2026-12-01
tags: [adsense, pinterest, legal, compliance]
---

# AdSense & ToS Compliance

Related: [[00-Index]] | [[Architecture]]

## Google AdSense Readiness Checklist
- [x] Dedicated `privacy.html` with Google AdSense cookie & `adssettings.google.com` opt-out disclosure
- [x] Dedicated `terms.html`, `dmca.html`, `about.html`, and `contact.html`
- [x] Cookie consent banner (`cookie-banner`) persisted in `localStorage`
- [x] Responsive ad-slot containers (`top-banner`, `in-content`) clearly labeled `Advertisement`
- [x] `ads.txt`, `robots.txt`, and `sitemap.xml` included
- [ ] **Before going live**: Replace `ca-pub-XXXXXXXXXXXXXXXX` in `index.html`, `pub-0000000000000000` in `ads.txt`, `example.com` in `robots.txt`/`sitemap.xml`, and the contact email in `contact.html`.

## Pinterest Terms of Service Alignment
- Explicit non-affiliation disclaimer with **Pinterest, Inc.** and **Google LLC**
- Personal / authorized / fair-use archiving restriction in `terms.html` and FAQ
- No automated bulk scraping, no server-side caching or media redistribution
