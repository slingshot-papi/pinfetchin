/**
 * PinFetch API Client (/api/v1).
 * Centralizes fetch error handling and media download/preview URL construction.
 */

window.PinFetchAPI = (() => {
    const API_BASE = '/api/v1';

    const sanitizeTitle = (str) =>
        (str || 'pinterest_video').replace(/[^a-zA-Z0-9_-]/g, '_').substring(0, 50);

    const buildDownloadUrl = (fmtOrUrl, title, type, inline = false) => {
        const targetUrl = typeof fmtOrUrl === 'string' ? fmtOrUrl : fmtOrUrl.url;
        const audioUrl = typeof fmtOrUrl === 'object' && fmtOrUrl.audio_url ? fmtOrUrl.audio_url : '';
        let qs = `${API_BASE}/download?url=${encodeURIComponent(targetUrl)}&title=${encodeURIComponent(title || 'pinterest_video')}&type=${encodeURIComponent(type || 'video')}`;
        if (audioUrl) qs += `&audio_url=${encodeURIComponent(audioUrl)}`;
        if (inline) qs += '&inline=1';
        return qs;
    };

    const buildAudioUrl = (mediaUrl, title) =>
        `${API_BASE}/audio?url=${encodeURIComponent(mediaUrl)}&title=${encodeURIComponent(title || 'pinterest_audio')}`;

    const extractMedia = async (rawUrl) => {
        const response = await fetch(`${API_BASE}/extract`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Accept': 'application/json',
            },
            body: JSON.stringify({ url: rawUrl }),
        });

        let payload = null;
        try {
            payload = await response.json();
        } catch (_) {
            throw new Error(`Server returned an unexpected response (${response.status}).`);
        }

        if (!response.ok || !payload || !payload.success) {
            throw new Error((payload && payload.error) || 'Failed to extract media from this pin.');
        }
        return payload;
    };

    return {
        sanitizeTitle,
        buildDownloadUrl,
        buildAudioUrl,
        extractMedia,
    };
})();
