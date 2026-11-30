/**
 * Reusable DOM-safe UI Components for PinFetch.
 * Uses textContent and validated https:// URLs to prevent DOM XSS.
 */

window.PinFetchUI = (() => {
    const safeHttpsUrl = (url, fallback = '') =>
        typeof url === 'string' && (url.startsWith('https://') || url.startsWith('/')) ? url : fallback;

    const createDownloadSvg = (size = 14) => {
        const ns = 'http://www.w3.org/2000/svg';
        const svg = document.createElementNS(ns, 'svg');
        svg.setAttribute('viewBox', '0 0 24 24');
        svg.setAttribute('width', String(size));
        svg.setAttribute('height', String(size));
        svg.setAttribute('fill', 'none');
        svg.setAttribute('stroke', 'currentColor');
        svg.setAttribute('stroke-width', '2.5');

        const path = document.createElementNS(ns, 'path');
        path.setAttribute('d', 'M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4');
        const poly = document.createElementNS(ns, 'polyline');
        poly.setAttribute('points', '7 10 12 15 17 10');
        const line = document.createElementNS(ns, 'line');
        line.setAttribute('x1', '12');
        line.setAttribute('y1', '15');
        line.setAttribute('x2', '12');
        line.setAttribute('y2', '3');

        svg.appendChild(path);
        svg.appendChild(poly);
        svg.appendChild(line);
        return svg;
    };

    const showToast = (message) => {
        const toast = document.getElementById('toast');
        if (!toast) return;
        toast.textContent = message;
        toast.classList.add('show');
        setTimeout(() => toast.classList.remove('show'), 3000);
    };

    const renderFormats = (container, data, api) => {
        container.innerHTML = '';
        if (!data.formats || data.formats.length === 0) return;

        data.formats.forEach((fmt) => {
            const row = document.createElement('div');
            row.className = 'format-row';

            const isHD =
                fmt.height >= 720 ||
                (fmt.quality && (fmt.quality.includes('HD') || fmt.quality.includes('Original')));
            const fileExt = (data.type === 'image' || fmt.is_image) ? (fmt.ext || 'jpg') : 'mp4';

            const titleWrap = document.createElement('div');
            titleWrap.className = 'format-title-wrap';

            const badge = document.createElement('span');
            badge.className = `badge-res ${isHD ? 'hd' : ''}`;
            badge.textContent = fmt.quality || 'Standard';

            const meta = document.createElement('span');
            meta.className = 'format-meta-text';
            meta.textContent = `${fmt.resolution || ''} • ${fileExt.toUpperCase()}`;

            titleWrap.appendChild(badge);
            titleWrap.appendChild(meta);

            const dlLink = document.createElement('a');
            dlLink.href = api.buildDownloadUrl(fmt, data.title, data.type);
            dlLink.className = 'btn-format-dl';
            dlLink.setAttribute('download', `${api.sanitizeTitle(data.title)}.${fileExt}`);
            dlLink.appendChild(createDownloadSvg(14));

            const dlSpan = document.createElement('span');
            dlSpan.textContent = `Download .${fileExt.toUpperCase()}`;
            dlLink.appendChild(dlSpan);

            row.appendChild(titleWrap);
            row.appendChild(dlLink);
            container.appendChild(row);
        });
    };

    const renderCarousel = (section, grid, countEl, data, api) => {
        if (!section || !grid || !countEl) return;
        if (!data.is_carousel || !data.images || data.images.length <= 1) {
            section.style.display = 'none';
            return;
        }

        countEl.textContent = String(data.images.length);
        grid.innerHTML = '';

        data.images.forEach((img, idx) => {
            const card = document.createElement('div');
            card.className = 'carousel-card';

            const rawThumb = (img.resolutions && img.resolutions[2]) ? img.resolutions[2].url : img.original_url;
            const safeExt = (img.ext || 'jpg').replace(/[^a-z0-9]/gi, '').toLowerCase() || 'jpg';

            const imgWrap = document.createElement('div');
            imgWrap.className = 'carousel-img-wrap';

            const thumbImg = document.createElement('img');
            thumbImg.className = 'carousel-thumb';
            thumbImg.src = safeHttpsUrl(rawThumb, '/static/icons/favicon.svg');
            thumbImg.alt = `Pin photo ${idx + 1}`;
            thumbImg.loading = 'lazy';

            const numSpan = document.createElement('span');
            numSpan.className = 'carousel-photo-num';
            numSpan.textContent = `#${idx + 1}`;

            imgWrap.appendChild(thumbImg);
            imgWrap.appendChild(numSpan);

            const bodyDiv = document.createElement('div');
            bodyDiv.className = 'carousel-body';

            const dlBtn = document.createElement('a');
            dlBtn.href = api.buildDownloadUrl(img.original_url, `${data.title}_photo_${idx + 1}`, 'image');
            dlBtn.className = 'carousel-btn-dl';
            dlBtn.setAttribute('download', `${api.sanitizeTitle(data.title)}_photo_${idx + 1}.${safeExt}`);
            dlBtn.appendChild(createDownloadSvg(13));

            const btnSpan = document.createElement('span');
            btnSpan.textContent = 'Download HD';
            dlBtn.appendChild(btnSpan);

            bodyDiv.appendChild(dlBtn);
            card.appendChild(imgWrap);
            card.appendChild(bodyDiv);
            grid.appendChild(card);
        });

        section.style.display = 'block';
    };

    const renderHistory = (section, grid, historyList, onSelect) => {
        if (!section || !grid) return;
        if (!historyList || historyList.length === 0) {
            section.style.display = 'none';
            return;
        }

        grid.innerHTML = '';
        historyList.forEach((item) => {
            const card = document.createElement('div');
            card.className = 'history-card';

            const thumb = document.createElement('img');
            thumb.className = 'history-thumb';
            thumb.src = safeHttpsUrl(item.thumbnail, '/static/icons/favicon.svg');
            thumb.alt = 'Pin thumbnail';
            thumb.loading = 'lazy';

            const details = document.createElement('div');
            details.className = 'history-details';

            const titleEl = document.createElement('div');
            titleEl.className = 'history-title';
            titleEl.title = item.title || '';
            titleEl.textContent = item.title || 'Pinterest Video';

            const reloadBtn = document.createElement('button');
            reloadBtn.className = 'history-btn-reload';
            reloadBtn.textContent = 'Load Pin →';
            reloadBtn.addEventListener('click', () => onSelect(item.url));

            details.appendChild(titleEl);
            details.appendChild(reloadBtn);
            card.appendChild(thumb);
            card.appendChild(details);
            grid.appendChild(card);
        });

        section.style.display = 'block';
    };

    return {
        safeHttpsUrl,
        showToast,
        renderFormats,
        renderCarousel,
        renderHistory,
    };
})();
