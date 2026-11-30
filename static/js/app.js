/**
 * PinFetch Main Frontend Controller.
 * Connects PinFetchState, PinFetchAPI, and PinFetchUI to page DOM events.
 */

document.addEventListener('DOMContentLoaded', () => {
    const State = window.PinFetchState;
    const API = window.PinFetchAPI;
    const UI = window.PinFetchUI;

    const downloadForm = document.getElementById('downloadForm');
    const pinUrlInput = document.getElementById('pinUrlInput');
    const clearBtn = document.getElementById('clearBtn');
    const pasteBtn = document.getElementById('pasteBtn');
    const fetchBtn = document.getElementById('fetchBtn');
    const loadingBox = document.getElementById('loadingBox');
    const loadingStepTitle = document.getElementById('loadingStepTitle');
    const loadingStepDesc = document.getElementById('loadingStepDesc');
    const errorBox = document.getElementById('errorBox');
    const errorMessage = document.getElementById('errorMessage');

    const resultSection = document.getElementById('resultSection');
    const videoPreview = document.getElementById('videoPreview');
    const imagePreviewContainer = document.getElementById('imagePreviewContainer');
    const imagePreview = document.getElementById('imagePreview');
    const resultTitle = document.getElementById('resultTitle');
    const creatorLink = document.getElementById('creatorLink');
    const badgeDuration = document.getElementById('badgeDuration');
    const badgeQuality = document.getElementById('badgeQuality');
    const badgeType = document.getElementById('badgeType');

    const btnPrimaryDownload = document.getElementById('btnPrimaryDownload');
    const primaryDlSubtext = document.getElementById('primaryDlSubtext');
    const formatsListContainer = document.getElementById('formatsListContainer');
    const btnDownloadAudio = document.getElementById('btnDownloadAudio');
    const btnDownloadThumbnail = document.getElementById('btnDownloadThumbnail');
    const btnCopyLink = document.getElementById('btnCopyLink');
    const copyLinkText = document.getElementById('copyLinkText');

    const carouselSection = document.getElementById('carouselSection');
    const carouselGrid = document.getElementById('carouselGrid');
    const carouselCount = document.getElementById('carouselCount');

    const themeToggleBtn = document.getElementById('themeToggleBtn');
    const themeIconSun = document.getElementById('themeIconSun');
    const themeIconMoon = document.getElementById('themeIconMoon');

    const historySection = document.getElementById('historySection');
    const historyGrid = document.getElementById('historyGrid');
    const clearHistoryBtn = document.getElementById('clearHistoryBtn');

    const updateInputState = () => {
        clearBtn.style.display = pinUrlInput.value.trim().length > 0 ? 'flex' : 'none';
    };

    const renderMediaResult = (data) => {
        resultTitle.textContent = data.title || 'Pinterest Media';

        if (data.uploader) {
            creatorLink.textContent = data.uploader;
            creatorLink.href = UI.safeHttpsUrl(data.uploader_url || data.webpage_url, '#');
        } else {
            creatorLink.textContent = 'Pinterest Creator';
            creatorLink.href = '#';
        }

        if (data.duration_str) {
            badgeDuration.textContent = `⏱ ${data.duration_str}`;
            badgeDuration.style.display = 'inline-block';
        } else {
            badgeDuration.style.display = 'none';
        }

        if (data.type === 'image') {
            badgeType.textContent = (data.is_carousel && data.images)
                ? `📸 Gallery (${data.images.length} Photos)`
                : '🖼 HD Image';
            badgeType.style.background = 'rgba(230, 0, 35, 0.15)';
            badgeType.style.color = '#FF5A79';
            badgeType.style.borderColor = 'rgba(230, 0, 35, 0.3)';
        } else {
            badgeType.textContent = '🎬 MP4 Video';
            badgeType.style.background = 'var(--bg-surface)';
            badgeType.style.color = 'var(--text-secondary)';
            badgeType.style.borderColor = 'var(--border-subtle)';
        }

        const bestFormat = (data.formats && data.formats.length > 0) ? data.formats[0] : null;

        if (data.type === 'video' && (data.preview_url || (bestFormat && bestFormat.url))) {
            const rawPreviewUrl = data.preview_url || bestFormat.url;
            const previewTarget = bestFormat && bestFormat.url === rawPreviewUrl ? bestFormat : rawPreviewUrl;
            const proxyPreviewUrl = API.buildDownloadUrl(previewTarget, data.title, 'video', true);

            imagePreviewContainer.style.display = 'none';
            videoPreview.style.display = 'block';
            if (data.thumbnail) {
                videoPreview.poster = UI.safeHttpsUrl(data.thumbnail);
            } else {
                videoPreview.removeAttribute('poster');
            }
            videoPreview.src = rawPreviewUrl.includes('.m3u8') ? proxyPreviewUrl : rawPreviewUrl;
            videoPreview.onerror = () => {
                if (!videoPreview.src.includes('/download')) {
                    videoPreview.src = proxyPreviewUrl;
                    videoPreview.load();
                }
            };
            videoPreview.load();
        } else if (data.thumbnail || data.preview_url) {
            videoPreview.style.display = 'none';
            imagePreviewContainer.style.display = 'flex';
            imagePreview.src = UI.safeHttpsUrl(data.preview_url || data.thumbnail);
        }

        if (bestFormat) {
            badgeQuality.textContent = bestFormat.quality || (data.type === 'image' ? 'Original Max-Res' : 'HD');
            badgeQuality.style.display = 'inline-block';

            const isImage = (data.type === 'image' || bestFormat.is_image);
            const primaryExt = isImage ? (bestFormat.ext || 'jpg') : 'mp4';

            btnPrimaryDownload.href = API.buildDownloadUrl(bestFormat, data.title, data.type);
            btnPrimaryDownload.setAttribute('download', `${API.sanitizeTitle(data.title)}.${primaryExt}`);

            const dlMainText = btnPrimaryDownload.querySelector('.dl-main-text');
            if (isImage) {
                dlMainText.textContent = 'Download Original Image';
                primaryDlSubtext.textContent = `${bestFormat.quality} (Uncompressed .${primaryExt.toUpperCase()})`;
            } else {
                dlMainText.textContent = 'Download Best Quality MP4';
                primaryDlSubtext.textContent = `${bestFormat.quality} (${bestFormat.resolution || 'HD'} • .MP4)`;
            }
        }

        UI.renderFormats(formatsListContainer, data, API);
        UI.renderCarousel(carouselSection, carouselGrid, carouselCount, data, API);

        if (bestFormat && data.type === 'video') {
            btnDownloadAudio.style.display = 'inline-flex';
            btnDownloadAudio.href = API.buildAudioUrl(bestFormat.audio_url || bestFormat.url, data.title);
            btnDownloadAudio.setAttribute('download', `${API.sanitizeTitle(data.title)}.mp3`);
        } else {
            btnDownloadAudio.style.display = 'none';
        }

        if (data.thumbnail) {
            btnDownloadThumbnail.style.display = 'inline-flex';
            btnDownloadThumbnail.href = API.buildDownloadUrl(data.thumbnail, data.title, 'image');
            btnDownloadThumbnail.setAttribute('download', `${API.sanitizeTitle(data.title)}_cover.jpg`);
        } else {
            btnDownloadThumbnail.style.display = 'none';
        }

        const linkLabel = data.type === 'image' ? 'Image Link' : 'Video Link';
        copyLinkText.textContent = `Copy ${linkLabel}`;
        btnCopyLink.onclick = () => {
            if (bestFormat && bestFormat.url) {
                navigator.clipboard.writeText(bestFormat.url).then(() => {
                    copyLinkText.textContent = 'Link Copied!';
                    UI.showToast(`Direct ${linkLabel.toLowerCase()} copied to clipboard!`);
                    setTimeout(() => {
                        copyLinkText.textContent = `Copy ${linkLabel}`;
                    }, 2500);
                }).catch(() => UI.showToast('Failed to copy link.'));
            }
        };

        resultSection.style.display = 'block';
        resultSection.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    };

    const handleFetch = async () => {
        const rawUrl = pinUrlInput.value.trim();
        if (!rawUrl) {
            State.setError('Please enter or paste a Pinterest URL.');
            pinUrlInput.focus();
            return;
        }

        videoPreview.pause();
        videoPreview.removeAttribute('src');
        videoPreview.load();
        resultSection.style.display = 'none';

        State.setLoading(true);
        loadingStepTitle.textContent = 'Resolving Pinterest Link...';
        loadingStepDesc.textContent = 'Contacting Pinterest CDN and verifying media...';

        const stepTimer = setTimeout(() => {
            loadingStepTitle.textContent = 'Extracting Video Streams...';
            loadingStepDesc.textContent = 'Parsing HD resolutions and direct video formats...';
        }, 1200);

        try {
            const result = await API.extractMedia(rawUrl);
            clearTimeout(stepTimer);
            State.setMedia(result);
            renderMediaResult(result);
            State.addHistoryItem(result);
        } catch (err) {
            clearTimeout(stepTimer);
            State.setError(err.message || 'An unexpected error occurred. Please try again.');
        }
    };

    // React to state updates (theme, loading, errors, history)
    State.subscribe((s) => {
        themeIconSun.style.display = s.theme === 'dark' ? 'block' : 'none';
        themeIconMoon.style.display = s.theme === 'dark' ? 'none' : 'block';

        loadingBox.style.display = s.isLoading ? 'flex' : 'none';
        fetchBtn.disabled = s.isLoading;
        fetchBtn.style.opacity = s.isLoading ? '0.7' : '1';

        if (s.error) {
            errorMessage.textContent = s.error;
            errorBox.style.display = 'flex';
            errorBox.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
        } else {
            errorBox.style.display = 'none';
        }

        UI.renderHistory(historySection, historyGrid, s.history, (selectedUrl) => {
            pinUrlInput.value = selectedUrl;
            updateInputState();
            handleFetch();
        });
    });

    // Bind UI Events
    themeToggleBtn.addEventListener('click', () => {
        State.setTheme(State.getState().theme === 'dark' ? 'light' : 'dark');
    });

    pinUrlInput.addEventListener('input', updateInputState);
    clearBtn.addEventListener('click', () => {
        pinUrlInput.value = '';
        updateInputState();
        pinUrlInput.focus();
    });

    pasteBtn.addEventListener('click', async () => {
        try {
            if (navigator.clipboard && navigator.clipboard.readText) {
                const text = await navigator.clipboard.readText();
                if (text && text.trim()) {
                    pinUrlInput.value = text.trim();
                    updateInputState();
                    UI.showToast('Link pasted from clipboard!');
                    handleFetch();
                } else {
                    UI.showToast('Clipboard is empty');
                }
            } else {
                pinUrlInput.focus();
                UI.showToast('Please paste the URL manually');
            }
        } catch (_) {
            pinUrlInput.focus();
            UI.showToast('Permission to access clipboard denied');
        }
    });

    document.querySelectorAll('.sample-pill').forEach((pill) => {
        pill.addEventListener('click', (e) => {
            e.preventDefault();
            e.stopPropagation();
            const sampleUrl = pill.getAttribute('data-url');
            if (sampleUrl) {
                pinUrlInput.value = sampleUrl;
                updateInputState();
                handleFetch();
            }
        });
    });

    const tabButtons = document.querySelectorAll('.guide-tab-btn');
    const tabContents = document.querySelectorAll('.tab-content');
    tabButtons.forEach((btn) => {
        btn.addEventListener('click', () => {
            tabButtons.forEach((b) => b.classList.remove('active'));
            tabContents.forEach((c) => c.classList.remove('active'));
            btn.classList.add('active');
            const target = document.getElementById(btn.getAttribute('data-tab'));
            if (target) target.classList.add('active');
        });
    });

    downloadForm.addEventListener('submit', (e) => {
        e.preventDefault();
        handleFetch();
    });

    clearHistoryBtn.addEventListener('click', () => {
        State.clearHistory();
        UI.showToast('Download history cleared');
    });

    State.init();
});
