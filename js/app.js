(function () {
  "use strict";

  const HISTORY_KEY = "pinsave_static_history_v1";
  const CONSENT_KEY = "pinsave_cookie_consent_v1";

  const form = document.getElementById("download-form");
  const urlInput = document.getElementById("pin-url");
  const pasteBtn = document.getElementById("paste-btn");
  const proxySelect = document.getElementById("proxy-select");
  const customProxyWrap = document.getElementById("custom-proxy-wrap");
  const customProxyInput = document.getElementById("custom-proxy-url");
  const statusBanner = document.getElementById("status-banner");
  const resultCard = document.getElementById("result-card");
  const resultMediaWrap = document.getElementById("result-media-wrap");
  const resultTitle = document.getElementById("result-title");
  const resultInfo = document.getElementById("result-info");
  const downloadLink = document.getElementById("download-link");
  const copyUrlBtn = document.getElementById("copy-url-btn");
  const saveObsidianBtn = document.getElementById("save-obsidian-btn");
  const historyList = document.getElementById("history-list");
  const clearHistoryBtn = document.getElementById("clear-history-btn");
  const bookmarkletLink = document.getElementById("bookmarklet-link");
  const copyBookmarkletBtn = document.getElementById("copy-bookmarklet-btn");
  const navToggle = document.getElementById("nav-toggle");
  const primaryNav = document.getElementById("primary-nav");
  const cookieBanner = document.getElementById("cookie-banner");
  const acceptCookiesBtn = document.getElementById("accept-cookies-btn");
  const declineCookiesBtn = document.getElementById("decline-cookies-btn");
  const yearEl = document.getElementById("year");

  let currentMedia = null;

  if (yearEl) {
    yearEl.textContent = String(new Date().getFullYear());
  }

  // Mobile navigation toggle
  if (navToggle && primaryNav) {
    navToggle.addEventListener("click", function () {
      const isOpen = primaryNav.classList.toggle("open");
      navToggle.setAttribute("aria-expanded", String(isOpen));
    });
  }

  // Cookie consent banner
  if (cookieBanner) {
    const savedConsent = localStorage.getItem(CONSENT_KEY);
    if (!savedConsent) {
      cookieBanner.classList.remove("hidden");
    }
    if (acceptCookiesBtn) {
      acceptCookiesBtn.addEventListener("click", function () {
        localStorage.setItem(CONSENT_KEY, "accepted");
        cookieBanner.classList.add("hidden");
      });
    }
    if (declineCookiesBtn) {
      declineCookiesBtn.addEventListener("click", function () {
        localStorage.setItem(CONSENT_KEY, "essential");
        cookieBanner.classList.add("hidden");
      });
    }
  }

  // If on a legal/info page without the downloader form, stop here
  if (!form) {
    return;
  }

  function showStatus(message, type) {
    statusBanner.textContent = message;
    statusBanner.className = "status-banner " + (type || "info");
    statusBanner.classList.remove("hidden");
  }

  function hideStatus() {
    statusBanner.classList.add("hidden");
  }

  function upgradePinimgUrl(url) {
    // Upgrade Pinterest thumbnail paths (/236x/, /474x/, /564x/, /736x/) to /originals/
    return url.replace(
      /^(https?:\/\/i\.pinimg\.com\/)(?:236x|474x|564x|736x|1200x)(\/)/i,
      "$1originals$2"
    );
  }

  function isDirectMediaUrl(url) {
    return /^https?:\/\/(?:i|v)\.pinimg\.com\//i.test(url) ||
      /\.(?:jpg|jpeg|png|webp|gif|mp4)(?:\?.*)?$/i.test(url);
  }

  function detectMediaType(url) {
    return /\.mp4(?:\?.*)?$/i.test(url) || /^https?:\/\/v\.pinimg\.com\//i.test(url)
      ? "video"
      : "image";
  }

  function extractFromHtml(html, sourceUrl) {
    // 1. Try Open Graph video/image meta tags
    const ogVideo = html.match(/<meta[^>]+property=["']og:video(?::secure_url)?["'][^>]+content=["']([^"']+)["']/i) ||
      html.match(/<meta[^>]+content=["']([^"']+)["'][^>]+property=["']og:video(?::secure_url)?["']/i);
    const ogImage = html.match(/<meta[^>]+property=["']og:image["'][^>]+content=["']([^"']+)["']/i) ||
      html.match(/<meta[^>]+content=["']([^"']+)["'][^>]+property=["']og:image["']/i);
    const ogTitle = html.match(/<meta[^>]+property=["']og:title["'][^>]+content=["']([^"']+)["']/i) ||
      html.match(/<title>([^<]+)<\/title>/i);

    // 2. Try direct mp4 / originals URLs inside embedded JSON
    const mp4Match = html.match(/https:\/\/v\.pinimg\.com\/videos\/[^\s"'\\]+\.mp4/i);
    const origImgMatch = html.match(/https:\/\/i\.pinimg\.com\/originals\/[^\s"'\\]+/i);

    let mediaUrl = null;
    let mediaType = "image";

    if (mp4Match) {
      mediaUrl = mp4Match[0];
      mediaType = "video";
    } else if (ogVideo && /\.mp4/i.test(ogVideo[1])) {
      mediaUrl = ogVideo[1];
      mediaType = "video";
    } else if (origImgMatch) {
      mediaUrl = origImgMatch[0];
      mediaType = "image";
    } else if (ogImage) {
      mediaUrl = upgradePinimgUrl(ogImage[1]);
      mediaType = "image";
    }

    if (!mediaUrl) {
      return null;
    }

    return {
      mediaUrl: mediaUrl.replace(/\\u002F/g, "/"),
      mediaType: mediaType,
      title: ogTitle ? ogTitle[1].trim() : "Pinterest Media",
      sourceUrl: sourceUrl,
      fetchedAt: new Date().toISOString()
    };
  }

  function buildRelayUrl(targetUrl) {
    const mode = proxySelect.value;
    if (mode === "direct") {
      return null;
    }
    if (mode === "allorigins") {
      return "https://api.allorigins.win/raw?url=" + encodeURIComponent(targetUrl);
    }
    if (mode === "corsproxy") {
      return "https://corsproxy.io/?" + encodeURIComponent(targetUrl);
    }
    if (mode === "custom") {
      const prefix = (customProxyInput.value || "").trim();
      if (!prefix) {
        throw new Error("Please enter a custom CORS relay prefix URL.");
      }
      return prefix + encodeURIComponent(targetUrl);
    }
    return null;
  }

  async function resolvePinUrl(rawUrl) {
    const cleanUrl = rawUrl.trim();
    if (!/^https?:\/\//i.test(cleanUrl)) {
      throw new Error("Please enter a valid http:// or https:// URL.");
    }

    if (isDirectMediaUrl(cleanUrl)) {
      const upgraded = upgradePinimgUrl(cleanUrl);
      return {
        mediaUrl: upgraded,
        mediaType: detectMediaType(upgraded),
        title: "Pinterest Direct Media",
        sourceUrl: cleanUrl,
        fetchedAt: new Date().toISOString()
      };
    }

    const relayUrl = buildRelayUrl(cleanUrl);
    if (!relayUrl) {
      throw new Error(
        "Direct mode cannot read pinterest.com pages due to browser CORS rules. Switch to a CORS Relay in Static Mode Options, paste an i.pinimg.com URL, or use the Zero-Proxy Bookmarklet."
      );
    }

    const response = await fetch(relayUrl);
    if (!response.ok) {
      throw new Error("Relay returned HTTP " + response.status + ". Try switching relays or use the Zero-Proxy Bookmarklet.");
    }

    const html = await response.text();
    const extracted = extractFromHtml(html, cleanUrl);
    if (!extracted) {
      throw new Error("Could not find image or video media on that page. Try the Zero-Proxy Bookmarklet directly on Pinterest.");
    }

    return extracted;
  }

  function renderResult(item) {
    currentMedia = item;
    resultMediaWrap.innerHTML = "";

    if (item.mediaType === "video") {
      const video = document.createElement("video");
      video.src = item.mediaUrl;
      video.controls = true;
      video.playsInline = true;
      resultMediaWrap.appendChild(video);
    } else {
      const img = document.createElement("img");
      img.src = item.mediaUrl;
      img.alt = item.title || "Pinterest image preview";
      img.loading = "lazy";
      resultMediaWrap.appendChild(img);
    }

    resultTitle.textContent = item.title || "Pinterest Media";
    resultInfo.textContent = item.mediaUrl;
    downloadLink.href = item.mediaUrl;
    const ext = item.mediaType === "video" ? "mp4" : "jpg";
    downloadLink.setAttribute("download", "pinsave-" + Date.now() + "." + ext);
    resultCard.classList.remove("hidden");
  }

  function loadHistory() {
    try {
      return JSON.parse(localStorage.getItem(HISTORY_KEY) || "[]");
    } catch (_) {
      return [];
    }
  }

  function saveToHistory(item) {
    const list = loadHistory().filter(function (entry) {
      return entry.mediaUrl !== item.mediaUrl;
    });
    list.unshift(item);
    localStorage.setItem(HISTORY_KEY, JSON.stringify(list.slice(0, 15)));
    renderHistory();
  }

  function renderHistory() {
    const list = loadHistory();
    historyList.innerHTML = "";
    if (!list.length) {
      historyList.innerHTML = '<p class="empty-state">No media fetched yet in this browser.</p>';
      return;
    }

    list.forEach(function (item) {
      const row = document.createElement("div");
      row.className = "history-item";

      const meta = document.createElement("div");
      meta.className = "history-item-meta";

      const title = document.createElement("div");
      title.className = "history-item-title";
      title.textContent = item.title || item.mediaUrl;

      const date = document.createElement("div");
      date.className = "history-item-date";
      date.textContent = new Date(item.fetchedAt).toLocaleString();

      meta.appendChild(title);
      meta.appendChild(date);

      const openBtn = document.createElement("button");
      openBtn.type = "button";
      openBtn.className = "btn btn-secondary btn-sm";
      openBtn.textContent = "Preview";
      openBtn.addEventListener("click", function () {
        renderResult(item);
        resultCard.scrollIntoView({ behavior: "smooth" });
      });

      row.appendChild(meta);
      row.appendChild(openBtn);
      historyList.appendChild(row);
    });
  }

  // Export current media as an Obsidian-compatible Markdown note
  function exportObsidianNote(item) {
    const dateStr = item.fetchedAt.slice(0, 10);
    const safeTitle = (item.title || "Pinterest Media").replace(/"/g, '\\"');
    const md = [
      "---",
      'title: "' + safeTitle + '"',
      "type: pinterest-media",
      "media_type: " + item.mediaType,
      "source_url: " + item.sourceUrl,
      "media_url: " + item.mediaUrl,
      "saved_at: " + item.fetchedAt,
      "tags: [pinterest, media-archive]",
      "---",
      "",
      "# " + (item.title || "Pinterest Media"),
      "",
      "- **Source**: " + item.sourceUrl,
      "- **Media URL**: " + item.mediaUrl,
      "- **Saved**: [[" + dateStr + "]]",
      "",
      item.mediaType === "video"
        ? "[Watch Video](" + item.mediaUrl + ")"
        : "![" + safeTitle + "](" + item.mediaUrl + ")",
      ""
    ].join("\n");

    const blob = new Blob([md], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "pin-" + dateStr + "-" + Date.now() + ".md";
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  // Force download via fetch->blob when CORS allows, otherwise fall back to opening the direct link
  downloadLink.addEventListener("click", async function (e) {
    if (!currentMedia) return;
    e.preventDefault();
    try {
      showStatus("Preparing direct download...", "info");
      const resp = await fetch(currentMedia.mediaUrl);
      if (!resp.ok) throw new Error("Direct fetch blocked");
      const blob = await resp.blob();
      const blobUrl = URL.createObjectURL(blob);
      const tempA = document.createElement("a");
      tempA.href = blobUrl;
      const ext = currentMedia.mediaType === "video" ? "mp4" : "jpg";
      tempA.download = "pinsave-" + Date.now() + "." + ext;
      document.body.appendChild(tempA);
      tempA.click();
      tempA.remove();
      URL.revokeObjectURL(blobUrl);
      showStatus("Download started!", "success");
    } catch (_) {
      window.open(currentMedia.mediaUrl, "_blank", "noopener,noreferrer");
      showStatus("Opened original media in a new tab (right-click or long-press to save).", "info");
    }
  });

  proxySelect.addEventListener("change", function () {
    if (proxySelect.value === "custom") {
      customProxyWrap.classList.remove("hidden");
    } else {
      customProxyWrap.classList.add("hidden");
    }
  });

  pasteBtn.addEventListener("click", async function () {
    try {
      const text = await navigator.clipboard.readText();
      urlInput.value = text.trim();
      urlInput.focus();
    } catch (_) {
      showStatus("Clipboard permission denied. Please paste manually.", "error");
    }
  });

  form.addEventListener("submit", async function (e) {
    e.preventDefault();
    hideStatus();
    const rawUrl = urlInput.value.trim();
    if (!rawUrl) {
      showStatus("Please paste a Pinterest URL first.", "error");
      return;
    }

    try {
      showStatus("Resolving media...", "info");
      const media = await resolvePinUrl(rawUrl);
      renderResult(media);
      saveToHistory(media);
      showStatus("Media ready to preview and download.", "success");
    } catch (err) {
      showStatus(err.message || "Failed to resolve media.", "error");
    }
  });

  copyUrlBtn.addEventListener("click", async function () {
    if (!currentMedia) return;
    try {
      await navigator.clipboard.writeText(currentMedia.mediaUrl);
      showStatus("Media URL copied to clipboard.", "success");
    } catch (_) {
      showStatus("Could not copy URL automatically.", "error");
    }
  });

  saveObsidianBtn.addEventListener("click", function () {
    if (!currentMedia) return;
    exportObsidianNote(currentMedia);
    showStatus("Exported Obsidian Markdown note (.md).", "success");
  });

  clearHistoryBtn.addEventListener("click", function () {
    localStorage.removeItem(HISTORY_KEY);
    renderHistory();
  });

  // Zero-Proxy Bookmarklet generator
  const currentBaseUrl = window.location.href.split("#")[0].split("?")[0];
  const bookmarkletCode =
    "javascript:(function(){var v=document.querySelector('video');var m=v&&v.src?v.src:'';if(!m){var imgs=[].slice.call(document.querySelectorAll('img')).filter(function(i){return /pinimg\\.com/.test(i.src)}).sort(function(a,b){return (b.naturalWidth*b.naturalHeight)-(a.naturalWidth*a.naturalHeight)});if(imgs[0])m=imgs[0].src.replace(/\\/(236x|474x|564x|736x)\\//,'/originals/');}if(!m){alert('No Pinterest media found on this page.');return;}window.open('" +
    currentBaseUrl +
    "?media='+encodeURIComponent(m)+'&title='+encodeURIComponent(document.title),'_blank');})();";

  if (bookmarkletLink) {
    bookmarkletLink.href = bookmarkletCode;
  }

  if (copyBookmarkletBtn) {
    copyBookmarkletBtn.addEventListener("click", async function () {
      try {
        await navigator.clipboard.writeText(bookmarkletCode);
        showStatus("Bookmarklet code copied! Create a new bookmark and paste it as the URL.", "success");
      } catch (_) {
        showStatus("Could not copy bookmarklet code.", "error");
      }
    });
  }

  // Handle incoming ?media=...&title=... from the Zero-Proxy Bookmarklet
  const params = new URLSearchParams(window.location.search);
  const incomingMedia = params.get("media");
  if (incomingMedia) {
    const incomingTitle = params.get("title") || "Pinterest Media";
    const item = {
      mediaUrl: upgradePinimgUrl(incomingMedia),
      mediaType: detectMediaType(incomingMedia),
      title: incomingTitle,
      sourceUrl: incomingMedia,
      fetchedAt: new Date().toISOString()
    };
    renderResult(item);
    saveToHistory(item);
    showStatus("Loaded media from Zero-Proxy Bookmarklet!", "success");
  }

  renderHistory();
})();
