# PinSave Static — Pinterest Image & Video Downloader

A 100% static, client-side Pinterest media downloader built with plain HTML, CSS, and JavaScript. No backend server, no database, and no cloud hosting required—works locally in your browser or on any static host (such as GitHub Pages) across PC and mobile devices.

## Features
- **Zero Cloud / Zero Backend**: Runs entirely in the browser.
- **PC & Mobile Responsive**: Touch-friendly layout with collapsible mobile navigation.
- **Resolution Upgrader**: Automatically upgrades `i.pinimg.com` thumbnail paths (`/236x/`, `/474x/`, `/564x/`, `/736x/`) to `/originals/`.
- **Zero-Proxy Bookmarklet**: Extract media directly from `pinterest.com` in your own browser without any CORS relay.
- **Obsidian Memory Integration**:
  - Includes an `obsidian-memory/` vault with `[[wikilinks]]` and architecture/compliance notes.
  - Built-in **Export Obsidian Note (.md)** button for any fetched Pin.
- **Google AdSense & Pinterest ToS Compatible**:
  - Includes `privacy.html`, `terms.html`, `dmca.html`, `about.html`, `contact.html`, `ads.txt`, `robots.txt`, `sitemap.xml`, cookie consent banner, and labeled ad-slot containers.

## Before Deploying for Google AdSense
1. Replace `ca-pub-XXXXXXXXXXXXXXXX` in `index.html` and uncomment the AdSense script.
2. Replace `pub-0000000000000000` in `ads.txt`.
3. Update `example.com` in `robots.txt` and `sitemap.xml` with your domain.
4. Update the contact email in `contact.html`.

## Pushing to Your GitHub Repository
```bash
git remote add origin https://github.com/<your-username>/<your-repo>.git
git branch -M main
git push -u origin main
```
