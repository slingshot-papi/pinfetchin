/**
 * Centralized Reactive State Store for PinFetch.
 * Manages theme, loading state, extracted media data, errors, and download history.
 */

window.PinFetchState = (() => {
    const HISTORY_KEY = 'pinfetch_recent_downloads';
    const THEME_KEY = 'pinfetch_theme';

    const state = {
        theme: 'dark',
        isLoading: false,
        error: null,
        media: null,
        history: [],
    };

    const listeners = new Set();

    const notify = () => {
        listeners.forEach((fn) => {
            try {
                fn(state);
            } catch (_) {
                // Isolate subscriber errors
            }
        });
    };

    const loadHistory = () => {
        try {
            const raw = localStorage.getItem(HISTORY_KEY);
            const parsed = JSON.parse(raw || '[]');
            return Array.isArray(parsed) ? parsed : [];
        } catch (_) {
            return [];
        }
    };

    const init = () => {
        let initialTheme = 'dark';
        try {
            const saved = localStorage.getItem(THEME_KEY);
            if (saved === 'light' || saved === 'dark') {
                initialTheme = saved;
            } else if (window.matchMedia && !window.matchMedia('(prefers-color-scheme: dark)').matches) {
                initialTheme = 'light';
            }
        } catch (_) {
            // localStorage unavailable
        }
        state.theme = initialTheme;
        state.history = loadHistory();
        document.documentElement.setAttribute('data-theme', state.theme);
        document.documentElement.setAttribute('data-bs-theme', state.theme);
        notify();
    };

    const setTheme = (theme) => {
        state.theme = theme === 'light' ? 'light' : 'dark';
        document.documentElement.setAttribute('data-theme', state.theme);
        document.documentElement.setAttribute('data-bs-theme', state.theme);
        try {
            localStorage.setItem(THEME_KEY, state.theme);
        } catch (_) {}
        notify();
    };

    const setLoading = (isLoading) => {
        state.isLoading = Boolean(isLoading);
        if (state.isLoading) state.error = null;
        notify();
    };

    const setError = (message) => {
        state.error = message || null;
        state.isLoading = false;
        notify();
    };

    const setMedia = (media) => {
        state.media = media || null;
        state.error = null;
        state.isLoading = false;
        notify();
    };

    const addHistoryItem = (item) => {
        if (!item || !item.id) return;
        try {
            const filtered = state.history.filter((x) => x.id !== item.id);
            filtered.unshift({
                id: item.id,
                title: item.title,
                thumbnail: item.thumbnail,
                url: item.webpage_url,
                date: new Date().toLocaleDateString(),
            });
            state.history = filtered.slice(0, 6);
            localStorage.setItem(HISTORY_KEY, JSON.stringify(state.history));
            notify();
        } catch (_) {}
    };

    const clearHistory = () => {
        state.history = [];
        try {
            localStorage.removeItem(HISTORY_KEY);
        } catch (_) {}
        notify();
    };

    const subscribe = (fn) => {
        listeners.add(fn);
        return () => listeners.delete(fn);
    };

    return {
        getState: () => state,
        init,
        setTheme,
        setLoading,
        setError,
        setMedia,
        addHistoryItem,
        clearHistory,
        subscribe,
    };
})();
