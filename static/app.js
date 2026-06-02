// ============ STATE ============
const $ = (id) => document.getElementById(id);
const chat = $('chat');
const input = $('input');
const sendBtn = $('send');
const micBtn = $('mic');
const sidebar = $('sidebar');
const sidebarOverlay = $('sidebar-overlay');
const convListEl = $('conv-list');
const convTitleEl = $('conv-title');
const attachedEl = $('attached-files');
const sheet = $('sheet');
const sheetOverlay = $('sheet-overlay');

let isStreaming = false;
let abortController = null;
let currentConvId = localStorage.getItem('claude_conv_id') || null;
let attachedFiles = [];
let recognition = null;
let isRecording = false;

// TTS
let ttsEnabled = localStorage.getItem('tts_enabled') === '1';
let ttsVoiceName = localStorage.getItem('tts_voice') || '';
let currentSpeechBuffer = '';

// Hands-free
let handsFreeEnabled = false;
let wakeRecognition = null;
let isInCommandMode = false;
let commandBuffer = '';
let commandTimer = null;

// Screen stream
let screenStreaming = false;
let screenInfo = null;
let screenImg = null;
let screenInteractive = false;

// Theme & font size
let currentTheme = localStorage.getItem('theme') || 'dark';
let currentFontSize = localStorage.getItem('font_size') || 'normal';
let modelPref = localStorage.getItem('model_pref') || ''; // '' | 'haiku' | 'sonnet' | 'opus'

// Search
let searchDebounce = null;

// Macros
let macros = [];
let editingMacroId = null;

// PiP
let pipOpen = false;

// Quick chips
const DEFAULT_CHIPS = [
    ['🎵', 'Spotify', 'Spotify aç'],
    ['📸', 'Ekran', 'Ekran görüntüsü al ve ne görüyorsun söyle'],
    ['📁', 'İndirilenler', 'İndirilenler klasöründe ne var?'],
    ['🖥️', 'Masaüstü', 'Masaüstündeki dosyaları listele'],
    ['📋', 'Açık uygulamalar', 'Açık tüm uygulamaları listele'],
    ['⏰', '10 dk sonra kapat', 'Bilgisayarımı 10 dakika sonra kapat'],
    ['💾', 'Disk', 'Disk kullanımını göster'],
    ['🌐', 'Tarayıcı', 'Hangi web sitesindeyim, sekmelerim ne?'],
];

marked.setOptions({ breaks: true });

// ============ HELPERS ============
function autoResize(el) {
    el.style.height = 'auto';
    el.style.height = Math.min(el.scrollHeight, 128) + 'px';
}

function onKey(e) {
    if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        send();
    }
}

function scrollToBottom() {
    requestAnimationFrame(() => { chat.scrollTop = chat.scrollHeight; });
}

function escapeHtml(text) {
    const d = document.createElement('div');
    d.textContent = text;
    return d.innerHTML;
}

function setCurrentConv(id) {
    currentConvId = id;
    if (id) localStorage.setItem('claude_conv_id', id); else localStorage.removeItem('claude_conv_id');
}

// ============ SIDEBAR ============
function openSidebar() {
    sidebar.classList.remove('sidebar-closed');
    sidebarOverlay.classList.remove('hidden');
    loadConversations();
    loadStats();
}
function closeSidebar() {
    sidebar.classList.add('sidebar-closed');
    sidebarOverlay.classList.add('hidden');
}

function onSearchInput(value) {
    clearTimeout(searchDebounce);
    searchDebounce = setTimeout(() => loadConversations(value), 220);
}

async function loadConversations(query = '') {
    try {
        const url = query ? '/conversations?q=' + encodeURIComponent(query) : '/conversations';
        const res = await fetch(url);
        const list = await res.json();
        convListEl.innerHTML = list.length === 0
            ? `<p class="text-gray-600 text-xs px-3 py-4 text-center">${query ? 'Sonuç yok' : 'Henüz sohbet yok'}</p>`
            : '';
        list.forEach(c => {
            const item = document.createElement('div');
            item.className = 'flex items-center gap-0.5 group';
            const isActive = c.id === currentConvId;
            const pinIcon = c.pinned ? '📌 ' : '';
            item.innerHTML = `
                <button class="flex-1 text-left text-sm px-3 py-2 rounded-lg ${isActive ? 'bg-[#1f1f1f] text-white' : 'text-gray-300 hover:bg-[#151515]'} truncate" data-id="${c.id}">
                    ${pinIcon}${escapeHtml(c.title || 'Sohbet')}
                </button>
                <button class="w-7 h-7 flex items-center justify-center text-gray-500 hover:text-[#d97757]" data-pin="${c.id}" title="Sabitle">
                    <svg width="13" height="13" viewBox="0 0 24 24" fill="${c.pinned ? 'currentColor' : 'none'}" stroke="currentColor" stroke-width="2"><path d="M12 2l2 6h6l-5 4 2 7-7-4-7 4 2-7-5-4h6z"/></svg>
                </button>
                <button class="w-7 h-7 flex items-center justify-center text-gray-500 hover:text-red-400" data-del="${c.id}">
                    <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="3 6 5 6 21 6"/><path d="M19 6l-2 14a2 2 0 01-2 2H9a2 2 0 01-2-2L5 6"/></svg>
                </button>`;
            item.querySelector('[data-id]').onclick = () => loadConversation(c.id);
            item.querySelector('[data-pin]').onclick = (e) => { e.stopPropagation(); togglePin(c.id); };
            item.querySelector('[data-del]').onclick = (e) => { e.stopPropagation(); deleteConversation(c.id); };
            convListEl.appendChild(item);
        });
    } catch(e) {}
}

async function togglePin(id) {
    try {
        await fetch('/conversations/' + id + '/pin', { method: 'PUT' });
        loadConversations($('conv-search').value);
    } catch(_) {}
}

async function loadConversation(id) {
    try {
        const res = await fetch('/conversations/' + id);
        if (!res.ok) throw new Error('not found');
        const data = await res.json();
        setCurrentConv(data.id);
        convTitleEl.textContent = data.title || 'Sohbet';
        chat.innerHTML = '';
        clearAttached();
        data.messages.forEach(m => {
            if (m.role === 'user') addUserMsg(m.content, m.id);
            else {
                const wrap = createAiContainer(false, m.id);
                if (m.tool_calls && m.tool_calls.length) m.tool_calls.forEach(t => {
                    if (t.share) renderShareCard(wrap, t.share);
                    else appendTool(wrap, t.name, t.input);
                });
                if (m.content) appendText(wrap, m.content);
            }
        });
        closeSidebar();
        scrollToBottom();
    } catch(e) {}
}

async function deleteConversation(id) {
    if (!confirm('Bu sohbeti silmek istediğine emin misin?')) return;
    await fetch('/conversations/' + id, { method: 'DELETE' });
    if (id === currentConvId) newChat();
    loadConversations();
}

async function deleteAllChats() {
    if (!confirm('TÜM sohbet geçmişini silmek istediğine emin misin?')) return;
    await fetch('/conversations', { method: 'DELETE' });
    newChat();
    loadConversations();
}

function newChat() {
    setCurrentConv(null);
    convTitleEl.textContent = 'Yeni Sohbet';
    chat.innerHTML = `
        <div id="greeting" class="text-center text-gray-500 text-sm pt-8">
            <div class="w-16 h-16 mx-auto rounded-2xl bg-gradient-to-br from-[#c96442] to-[#d97757] flex items-center justify-center mb-4">
                <svg width="36" height="36" viewBox="0 0 100 100">
                    <rect x="8" y="32" width="22" height="6" rx="3" fill="white" opacity="0.45"/>
                    <rect x="14" y="46" width="22" height="6" rx="3" fill="white" opacity="0.7"/>
                    <rect x="8" y="60" width="18" height="6" rx="3" fill="white" opacity="0.5"/>
                    <polygon points="40,40 40,30 75,50 40,70 40,60 28,60 28,40" fill="white"/>
                </svg>
            </div>
            <p class="mb-5 text-gray-400">Bilgisayara ne yapmamı istersin?</p>
            <div id="quick-chips" class="flex flex-wrap gap-2 justify-center px-4"></div>
            <div id="greeting-macros" class="px-4 mt-2"></div>
        </div>`;
    renderQuickChips();
    renderMacroChips();
    clearAttached();
    closeSidebar();
}

// ============ QUICK CHIPS ============
function getChips() {
    try {
        const saved = localStorage.getItem('quick_chips');
        if (saved) {
            const parsed = JSON.parse(saved);
            if (Array.isArray(parsed) && parsed.length) return parsed;
        }
    } catch(_) {}
    return DEFAULT_CHIPS;
}

function renderQuickChips() {
    const el = $('quick-chips');
    if (!el) return;
    const chips = getChips();
    el.innerHTML = chips.map(([icon, label, prompt]) => `
        <button class="quick-chip text-xs bg-[#1a1a1a] hover:bg-[#222] border border-[#2a2a2a] rounded-full px-3 py-1.5 text-gray-300" data-prompt="${escapeHtml(prompt)}">
            <span>${icon}</span> ${escapeHtml(label)}
        </button>
    `).join('');
    el.querySelectorAll('button').forEach(b => {
        b.onclick = () => quickSend(b.dataset.prompt);
    });

    const ta = $('custom-chips');
    if (ta) {
        ta.value = chips.map(c => c.join(' | ')).join('\n');
    }
}

function saveCustomChips() {
    const ta = $('custom-chips');
    const lines = ta.value.split('\n').map(l => l.trim()).filter(Boolean);
    const parsed = lines.map(l => l.split('|').map(s => s.trim())).filter(p => p.length === 3);
    if (parsed.length === 0) {
        localStorage.removeItem('quick_chips');
    } else {
        localStorage.setItem('quick_chips', JSON.stringify(parsed));
    }
    renderQuickChips();
    alert('Hızlı komutlar kaydedildi.');
}

function quickSend(text) {
    input.value = text;
    send();
}

// ============ MESSAGES ============
function clearGreeting() {
    const g = $('greeting');
    if (g) g.remove();
}

function addUserMsg(text, msgId = null) {
    clearGreeting();
    clearFollowups();
    const div = document.createElement('div');
    div.className = 'flex justify-end anim-msg';
    div.dataset.role = 'user';
    if (msgId) div.dataset.msgId = msgId;
    div.dataset.text = text;
    div.innerHTML = `<div class="msg-user max-w-[85%] rounded-2xl rounded-br-md px-4 py-2.5 text-white whitespace-pre-wrap">${escapeHtml(text)}</div>`;
    setupLongPress(div);
    chat.appendChild(div);
    scrollToBottom();
}

function createAiContainer(showIndicator = true, msgId = null) {
    clearGreeting();
    clearFollowups();
    const wrap = document.createElement('div');
    wrap.className = 'flex flex-col items-start gap-2 max-w-[92%] anim-msg';
    wrap.dataset.role = 'assistant';
    if (msgId) wrap.dataset.msgId = msgId;
    if (showIndicator) {
        const indicator = document.createElement('div');
        indicator.className = 'typing-indicator flex items-center gap-1 px-4 py-3 bg-[#151515] rounded-2xl';
        indicator.innerHTML = '<span class="typing-dot"></span><span class="typing-dot"></span><span class="typing-dot"></span>';
        wrap.appendChild(indicator);
    }
    setupLongPress(wrap);
    chat.appendChild(wrap);
    scrollToBottom();
    return wrap;
}

function attachCopyButtons(textDiv) {
    textDiv.querySelectorAll('pre').forEach(pre => {
        if (pre.querySelector('.copy-btn')) return;
        const btn = document.createElement('button');
        btn.className = 'copy-btn';
        btn.textContent = 'Kopyala';
        btn.onclick = (e) => {
            e.stopPropagation();
            const code = pre.querySelector('code')?.textContent || pre.textContent;
            navigator.clipboard.writeText(code);
            btn.textContent = 'Kopyalandı';
            setTimeout(() => btn.textContent = 'Kopyala', 1500);
        };
        pre.appendChild(btn);
    });
}

function appendText(wrap, text) {
    const indicator = wrap.querySelector('.typing-indicator');
    if (indicator) indicator.remove();
    let textDiv = wrap.querySelector('.ai-text');
    if (!textDiv) {
        textDiv = document.createElement('div');
        textDiv.className = 'msg-ai bg-[#151515] rounded-2xl rounded-bl-md px-4 py-3 text-gray-100 ai-text';
        textDiv.dataset.raw = '';
        wrap.appendChild(textDiv);
    }
    textDiv.dataset.raw += text;
    textDiv.innerHTML = marked.parse(textDiv.dataset.raw);
    attachCopyButtons(textDiv);
    scrollToBottom();
}

function appendTool(wrap, name, inputStr) {
    const indicator = wrap.querySelector('.typing-indicator');
    if (indicator) indicator.remove();
    const div = document.createElement('div');
    div.className = 'text-xs font-mono bg-[#0d0d0d] border border-[#1f1f1f] border-l-2 rounded-lg px-3 py-2 text-gray-400 max-w-full overflow-x-auto whitespace-nowrap';
    div.style.borderLeftColor = '#d97757';
    div.innerHTML = `<span class="text-[#d97757]">●</span> <span class="text-gray-300 font-semibold">${escapeHtml(name)}</span> <span class="text-gray-500 ml-1">${escapeHtml(inputStr)}</span>`;
    wrap.appendChild(div);
    scrollToBottom();
}

// ============ DOWNLOAD CARD ============
function formatBytes(b) {
    if (b == null) return '';
    if (b < 1024) return b + ' B';
    if (b < 1024*1024) return (b/1024).toFixed(1) + ' KB';
    if (b < 1024*1024*1024) return (b/(1024*1024)).toFixed(1) + ' MB';
    return (b/(1024*1024*1024)).toFixed(2) + ' GB';
}

function fileIcon(filename) {
    const ext = (filename.split('.').pop() || '').toLowerCase();
    if (['jpg','jpeg','png','gif','webp','svg','heic','bmp'].includes(ext)) return '🖼️';
    if (['mp4','mov','avi','mkv','webm','m4v'].includes(ext)) return '🎥';
    if (['mp3','wav','ogg','m4a','flac','opus'].includes(ext)) return '🎵';
    if (['pdf'].includes(ext)) return '📄';
    if (['zip','rar','7z','tar','gz','xz'].includes(ext)) return '📦';
    if (['doc','docx','odt','rtf'].includes(ext)) return '📝';
    if (['xls','xlsx','csv','ods'].includes(ext)) return '📊';
    if (['ppt','pptx','odp','key'].includes(ext)) return '📺';
    if (['txt','md','log'].includes(ext)) return '📃';
    if (['js','ts','tsx','jsx','py','go','rs','c','cpp','h','java','rb','php','html','css','json','xml','yaml','yml','sh','bat','ps1'].includes(ext)) return '💻';
    if (['exe','msi','app','deb','rpm','dmg'].includes(ext)) return '⚙️';
    return '📎';
}

function renderShareCard(wrap, data) {
    const indicator = wrap.querySelector('.typing-indicator');
    if (indicator) indicator.remove();
    const card = document.createElement('div');
    card.className = 'share-card anim-msg';
    card.innerHTML = `
        <div class="file-ic">${fileIcon(data.filename)}</div>
        <div class="file-info">
            <div class="file-name">${escapeHtml(data.filename)}</div>
            <div class="file-size">${formatBytes(data.size)}</div>
        </div>
        <a href="/d/${encodeURIComponent(data.token)}" download="${escapeHtml(data.filename)}" class="dl-btn">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><path d="M21 15v4a2 2 0 01-2 2H5a2 2 0 01-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>
            İndir
        </a>`;
    wrap.appendChild(card);
    scrollToBottom();
}

// ============ LONG-PRESS MENU ============
function setupLongPress(el) {
    let timer = null;
    let pressed = false;
    const start = (e) => {
        pressed = false;
        el.classList.add('msg-pressing');
        timer = setTimeout(() => {
            pressed = true;
            el.classList.remove('msg-pressing');
            if (navigator.vibrate) navigator.vibrate(40);
            showMsgMenu(el, e);
        }, 480);
    };
    const cancel = () => {
        clearTimeout(timer);
        el.classList.remove('msg-pressing');
    };
    el.addEventListener('touchstart', start, { passive: true });
    el.addEventListener('touchend', cancel);
    el.addEventListener('touchmove', cancel);
    el.addEventListener('touchcancel', cancel);
    el.addEventListener('contextmenu', (e) => { e.preventDefault(); pressed = true; showMsgMenu(el, e); });
}

function showMsgMenu(el, evt) {
    const role = el.dataset.role;
    const msgId = el.dataset.msgId;
    const text = el.dataset.text || el.querySelector('.ai-text')?.dataset.raw || '';

    const menu = $('msg-menu');
    const popover = $('msg-menu-popover');
    popover.innerHTML = '';

    const items = [
        { icon: '📋', label: 'Kopyala', fn: () => copyText(text) },
    ];

    if (role === 'user' && msgId) {
        items.push({ icon: '✏️', label: 'Düzenle ve gönder', fn: () => editMessage(msgId, text) });
    }
    if (role === 'assistant' && msgId) {
        items.push({ icon: '🔄', label: 'Yeniden üret', fn: () => regenerateLast() });
    }
    if (navigator.share) {
        items.push({ icon: '🔗', label: 'Paylaş', fn: () => navigator.share({ text }).catch(()=>{}) });
    }
    if (msgId) {
        items.push({ icon: '🗑️', label: 'Bu mesajı sil', danger: true, fn: () => deleteMsg(msgId, false) });
    }

    items.forEach(it => {
        const btn = document.createElement('button');
        if (it.danger) btn.classList.add('danger');
        btn.innerHTML = `<span>${it.icon}</span><span>${it.label}</span>`;
        btn.onclick = (e) => { e.stopPropagation(); closeMsgMenu(); it.fn(); };
        popover.appendChild(btn);
    });

    menu.classList.remove('hidden');
}

function closeMsgMenu() {
    $('msg-menu').classList.add('hidden');
}

async function copyText(text) {
    try {
        await navigator.clipboard.writeText(text);
        toast('Kopyalandı');
    } catch(_) {}
}

async function deleteMsg(msgId, alsoAfter) {
    try {
        const url = '/messages/' + msgId + (alsoAfter ? '?also_after=true' : '');
        await fetch(url, { method: 'DELETE' });
        if (currentConvId) await loadConversation(currentConvId);
    } catch(_) {}
}

function editMessage(msgId, originalText) {
    input.value = originalText;
    input.focus();
    autoResize(input);
    // Mark as edit
    sendBtn.dataset.editing = msgId;
    sendBtn.title = 'Düzenleyip gönder';
    toast('Düzenle ve gönder butonuna bas', 1500);
}

async function regenerateLast() {
    if (!currentConvId) return;
    try {
        const res = await fetch('/conversations/' + currentConvId + '/regenerate', { method: 'POST' });
        const data = await res.json();
        if (data.last_user_message) {
            // Reload UI then auto-resend
            await loadConversation(currentConvId);
            input.value = data.last_user_message;
            send();
        }
    } catch(_) {}
}

// ============ TOAST ============
let toastEl = null;
function toast(msg, ms = 1200) {
    if (!toastEl) {
        toastEl = document.createElement('div');
        toastEl.className = 'fixed bottom-24 left-1/2 -translate-x-1/2 bg-[#1a1a1a] border border-[#2a2a2a] rounded-full px-4 py-2 text-sm z-[70]';
        toastEl.style.transition = 'opacity .2s';
        document.body.appendChild(toastEl);
    }
    toastEl.textContent = msg;
    toastEl.style.opacity = '1';
    clearTimeout(toastEl._t);
    toastEl._t = setTimeout(() => { toastEl.style.opacity = '0'; }, ms);
}

// ============ THEME & FONT SIZE ============
function applyTheme(theme) {
    document.body.classList.toggle('theme-light', theme === 'light');
    document.querySelector('meta[name=theme-color]').setAttribute('content', theme === 'light' ? '#faf9f6' : '#0a0a0a');
    document.querySelectorAll('.theme-btn').forEach(b => {
        const active = b.dataset.theme === theme;
        b.classList.toggle('bg-[#d97757]', active);
        b.classList.toggle('text-white', active);
    });
}
function setTheme(theme) {
    currentTheme = theme;
    localStorage.setItem('theme', theme);
    applyTheme(theme);
}

function applyFontSize(size) {
    const map = { small: '13px', normal: '15px', large: '17px' };
    document.documentElement.style.setProperty('--app-font-size', map[size] || map.normal);
    document.body.style.fontSize = map[size] || map.normal;
    document.querySelectorAll('.fontsize-btn').forEach(b => {
        const active = b.dataset.fs === size;
        b.classList.toggle('bg-[#d97757]', active);
        b.classList.toggle('text-white', active);
    });
}
function setFontSize(size) {
    currentFontSize = size;
    localStorage.setItem('font_size', size);
    applyFontSize(size);
}

function applyModelPref(pref) {
    document.querySelectorAll('.model-btn').forEach(b => {
        const active = (b.dataset.model || '') === (pref || '');
        b.classList.toggle('bg-[#d97757]', active);
        b.classList.toggle('text-white', active);
    });
}
function setModelPref(pref) {
    modelPref = pref;
    if (pref) localStorage.setItem('model_pref', pref);
    else localStorage.removeItem('model_pref');
    applyModelPref(pref);
    // Update sidebar instantly
    const el = $('stat-model');
    if (el) {
        if (pref) el.textContent = fmtModel(pref);
        else loadStats();   // when "Otomatik" picked, fetch actual last-used
    }
    if (pref) toast(`Model: ${pref}`);
}

// ============ SETTINGS SUB-TABS ============
function switchSettingsSub(sub) {
    document.querySelectorAll('.settings-sub').forEach(b => {
        const active = b.dataset.sub === sub;
        b.classList.toggle('bg-[#1f1f1f]', active);
        b.classList.toggle('text-white', active);
        b.classList.toggle('text-gray-400', !active);
    });
    document.querySelectorAll('.settings-sub-panel').forEach(p => {
        p.classList.toggle('hidden', p.dataset.subPanel !== sub);
    });
}

function resetChips() {
    if (!confirm('Hızlı komutları varsayılana döndür?')) return;
    localStorage.removeItem('quick_chips');
    renderQuickChips();
    toast('Sıfırlandı');
}

// ============ MACROS ============
async function loadMacros() {
    try {
        const res = await fetch('/macros');
        macros = await res.json();
        renderMacros();
    } catch(_) {}
}

function renderMacros() {
    const list = $('macro-list');
    if (!list) return;
    if (macros.length === 0) {
        list.innerHTML = `<div class="col-span-2 text-center text-gray-500 text-sm py-8">
            <p>Henüz rutin yok</p>
            <p class="text-xs mt-1">"+ Yeni" ile ilk rutinini oluştur</p>
        </div>`;
        renderMacroChips();
        return;
    }
    list.innerHTML = macros.map(m => `
        <div class="bg-[#0a0a0a] border border-[#1f1f1f] rounded-xl p-3 flex flex-col gap-2 active:scale-95 transition cursor-pointer" data-macro-run="${m.id}">
            <div class="flex items-start justify-between">
                <div class="text-2xl">${escapeHtml(m.icon)}</div>
                <button class="text-gray-500 hover:text-white" data-macro-edit="${m.id}">
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 20h9"/><path d="M16.5 3.5a2.121 2.121 0 013 3L7 19l-4 1 1-4L16.5 3.5z"/></svg>
                </button>
            </div>
            <div class="font-medium text-sm truncate">${escapeHtml(m.name)}</div>
            <div class="text-xs text-gray-500 line-clamp-2">${escapeHtml((m.prompt || '').slice(0, 60))}${m.prompt && m.prompt.length > 60 ? '…' : ''}</div>
        </div>
    `).join('');
    list.querySelectorAll('[data-macro-run]').forEach(el => {
        el.addEventListener('click', (e) => {
            if (e.target.closest('[data-macro-edit]')) return;
            runMacro(el.dataset.macroRun);
        });
    });
    list.querySelectorAll('[data-macro-edit]').forEach(el => {
        el.addEventListener('click', (e) => { e.stopPropagation(); openMacroEditor(el.dataset.macroEdit); });
    });
    renderMacroChips();
}

function renderMacroChips() {
    const wrap = $('greeting-macros');
    if (!wrap) return;
    if (macros.length === 0) { wrap.innerHTML = ''; return; }
    wrap.innerHTML = `
        <div class="text-xs text-gray-500 uppercase tracking-wider mb-2 mt-2">Rutinlerim</div>
        <div class="flex flex-wrap gap-2 justify-center">
            ${macros.slice(0, 8).map(m => `
                <button class="quick-chip text-xs bg-[#1a1a1a] hover:bg-[#222] border border-[#2a2a2a] rounded-full px-3 py-1.5 text-gray-300" data-macro-id="${m.id}">
                    ${m.icon} ${escapeHtml(m.name)}
                </button>
            `).join('')}
        </div>`;
    wrap.querySelectorAll('[data-macro-id]').forEach(b => {
        b.onclick = () => runMacro(b.dataset.macroId);
    });
}

function runMacro(id) {
    const m = macros.find(x => x.id === id);
    if (!m) return;
    input.value = m.prompt;
    send();
    closeSheet();
}

function openMacroEditor(id = null) {
    editingMacroId = id;
    const m = id ? macros.find(x => x.id === id) : null;
    $('macro-editor-title').textContent = m ? 'Rutini Düzenle' : 'Yeni Rutin';
    $('macro-icon').value = m?.icon || '⚡';
    $('macro-name').value = m?.name || '';
    $('macro-prompt').value = m?.prompt || '';
    $('macro-delete-btn').classList.toggle('hidden', !m);
    $('macro-editor').classList.remove('hidden');
}

function closeMacroEditor() {
    $('macro-editor').classList.add('hidden');
    editingMacroId = null;
}

async function saveMacro() {
    const icon = $('macro-icon').value.trim() || '⚡';
    const name = $('macro-name').value.trim();
    const prompt = $('macro-prompt').value.trim();
    if (!name || !prompt) { toast('İsim ve komut gerekli'); return; }
    const body = JSON.stringify({ icon, name, prompt });
    const url = editingMacroId ? '/macros/' + editingMacroId : '/macros';
    await fetch(url, { method: editingMacroId ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' }, body });
    closeMacroEditor();
    await loadMacros();
    toast('Kaydedildi');
}

async function deleteCurrentMacro() {
    if (!editingMacroId) return;
    if (!confirm('Bu rutini sil?')) return;
    await fetch('/macros/' + editingMacroId, { method: 'DELETE' });
    closeMacroEditor();
    await loadMacros();
    toast('Silindi');
}

// ============ PIP (Floating mini screen) ============
function togglePip() {
    pipOpen = !pipOpen;
    const pip = $('pip');
    const pipImg = $('pip-img');
    if (pipOpen) {
        ensureScreenImg();
        const fpsEl = $('screen-fps');
        const fps = (fpsEl && fpsEl.value) || 6;
        pipImg.src = `/screen-stream?fps=${fps}&t=${Date.now()}`;
        pip.classList.remove('hidden');
        if (!screenStreaming && !$('screen-img').src) { /* fine */ }
    } else {
        pipImg.src = '';
        pip.classList.add('hidden');
    }
}

(function setupPipDrag() {
    const pip = $('pip');
    const handle = pip.querySelector('.pip-handle');
    const resize = pip.querySelector('.pip-resize');
    let mode = null, sx = 0, sy = 0, sw = 0, sh = 0, sl = 0, st = 0;

    function start(e, m) {
        e.preventDefault();
        e.stopPropagation();
        mode = m;
        const t = e.touches ? e.touches[0] : e;
        sx = t.clientX; sy = t.clientY;
        const r = pip.getBoundingClientRect();
        sw = r.width; sh = r.height; sl = r.left; st = r.top;
    }
    function move(e) {
        if (!mode) return;
        const t = e.touches ? e.touches[0] : e;
        const dx = t.clientX - sx;
        const dy = t.clientY - sy;
        if (mode === 'drag') {
            const nl = Math.max(0, Math.min(window.innerWidth - sw, sl + dx));
            const nt = Math.max(0, Math.min(window.innerHeight - sh, st + dy));
            pip.style.left = nl + 'px';
            pip.style.top = nt + 'px';
            pip.style.right = 'auto'; pip.style.bottom = 'auto';
        } else if (mode === 'resize') {
            const nw = Math.max(140, Math.min(window.innerWidth - sl, sw + dx));
            const nh = Math.max(90, Math.min(window.innerHeight - st, sh + dy));
            pip.style.width = nw + 'px';
            pip.style.height = nh + 'px';
        }
    }
    function end() { mode = null; }

    handle.addEventListener('touchstart', (e) => start(e, 'drag'), { passive: false });
    handle.addEventListener('mousedown', (e) => start(e, 'drag'));
    resize.addEventListener('touchstart', (e) => start(e, 'resize'), { passive: false });
    resize.addEventListener('mousedown', (e) => start(e, 'resize'));
    window.addEventListener('touchmove', move, { passive: false });
    window.addEventListener('mousemove', move);
    window.addEventListener('touchend', end);
    window.addEventListener('mouseup', end);
})();

// ============ FOLLOW-UPS ============
function clearFollowups() {
    const fu = chat.querySelector('.followups');
    if (fu) fu.remove();
}

function showFollowups(suggestions) {
    clearFollowups();
    if (!suggestions || !suggestions.length) return;
    const wrap = document.createElement('div');
    wrap.className = 'followups flex flex-wrap gap-2 px-1 anim-msg';
    suggestions.forEach(s => {
        const b = document.createElement('button');
        b.className = 'followup-chip';
        b.textContent = s;
        b.onclick = () => { input.value = s; send(); };
        wrap.appendChild(b);
    });
    chat.appendChild(wrap);
    scrollToBottom();
}

function generateFollowups(aiText) {
    if (!aiText || aiText.length < 30) return [];
    const lower = aiText.toLowerCase();
    const candidates = [];
    if (lower.includes('?') || /\b(seç|hangi|tercih)/i.test(lower)) candidates.push('Senin önerin nedir?');
    if (lower.length > 200) candidates.push('Daha kısa özetle');
    if (/\b(adım|aşama|önce|sonra)\b/i.test(lower)) candidates.push('Bir sonraki adıma geç');
    if (/\b(kod|fonksiyon|script)\b/i.test(lower)) candidates.push('Kodu açıkla');
    candidates.push('Detaylandır');
    candidates.push('Devam et');
    return candidates.slice(0, 3);
}

// ============ FILE UPLOAD ============
function clearAttached() { attachedFiles = []; attachedEl.innerHTML = ''; attachedEl.classList.add('hidden'); }
function renderAttached() {
    if (attachedFiles.length === 0) return attachedEl.classList.add('hidden');
    attachedEl.classList.remove('hidden');
    attachedEl.innerHTML = attachedFiles.map((f, i) => `
        <div class="file-chip">📎 <span class="text-gray-200">${escapeHtml(f.name)}</span>
            <button onclick="removeFile(${i})" class="text-gray-500 hover:text-red-400 ml-1">×</button>
        </div>`).join('');
}
function removeFile(i) { attachedFiles.splice(i, 1); renderAttached(); }
async function handleFiles(files) {
    for (const file of files) {
        const fd = new FormData();
        fd.append('file', file);
        try {
            const res = await fetch('/upload', { method: 'POST', body: fd });
            const data = await res.json();
            attachedFiles.push(data);
            renderAttached();
        } catch(e) {}
    }
    // reset all inputs so the same file can be re-selected
    ['file-input', 'gallery-input', 'camera-input'].forEach(id => {
        const el = $(id);
        if (el) el.value = '';
    });
}

// ============ ATTACH SOURCE MENU ============
function openAttachMenu(anchor) {
    const menu = $('attach-menu');
    const popover = $('attach-menu-popover');
    // Position popover above the anchor button
    const rect = anchor.getBoundingClientRect();
    popover.style.left = Math.max(8, rect.left) + 'px';
    popover.style.bottom = (window.innerHeight - rect.top + 8) + 'px';
    popover.style.top = 'auto';
    menu.classList.remove('hidden');
}

function closeAttachMenu() {
    $('attach-menu').classList.add('hidden');
}

async function pickFromCamera() {
    closeAttachMenu();
    // Native camera (Capacitor)
    if (inCapacitor && window.Capacitor.Plugins && window.Capacitor.Plugins.Camera) {
        try {
            const Camera = window.Capacitor.Plugins.Camera;
            const photo = await Camera.getPhoto({
                quality: 85,
                allowEditing: false,
                resultType: 'base64',
                source: 'CAMERA',
            });
            await uploadBase64(photo.base64String, photo.format || 'jpeg');
            return;
        } catch(e) {
            console.warn('Native camera failed:', e);
            // fall through to web fallback
        }
    }
    $('camera-input').click();
}

async function pickFromGallery() {
    closeAttachMenu();
    if (inCapacitor && window.Capacitor.Plugins && window.Capacitor.Plugins.Camera) {
        try {
            const Camera = window.Capacitor.Plugins.Camera;
            const photo = await Camera.getPhoto({
                quality: 90,
                allowEditing: false,
                resultType: 'base64',
                source: 'PHOTOS',
            });
            await uploadBase64(photo.base64String, photo.format || 'jpeg');
            return;
        } catch(e) { /* fall through */ }
    }
    $('gallery-input').click();
}

function pickFromFiles() {
    closeAttachMenu();
    $('file-input').click();
}

async function uploadBase64(base64, ext) {
    try {
        const bin = atob(base64);
        const arr = new Uint8Array(bin.length);
        for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
        const blob = new Blob([arr], { type: 'image/' + (ext || 'jpeg') });
        const fd = new FormData();
        const fname = `photo_${Date.now()}.${ext || 'jpeg'}`;
        fd.append('file', blob, fname);
        const res = await fetch('/upload', { method: 'POST', body: fd });
        const data = await res.json();
        attachedFiles.push(data);
        renderAttached();
    } catch(e) {
        console.warn('upload base64 failed:', e);
        toast('Fotoğraf yüklenemedi');
    }
}

// ============ VOICE INPUT ============
let nativeSR = null;             // Capacitor SpeechRecognition plugin handle
let micSafetyTimer = null;       // forces UI off if backend never reports stop
let micResumeWakeOnEnd = false;  // remember if hands-free should resume

function micUiOn() {
    isRecording = true;
    micBtn.classList.add('mic-recording', 'bg-[#d97757]', 'text-white');
    micBtn.classList.remove('text-gray-400');
    // Safety: if we somehow miss the "stopped" event, force off after 30s.
    clearTimeout(micSafetyTimer);
    micSafetyTimer = setTimeout(() => {
        if (isRecording) {
            console.warn('Mic safety timeout — forcing UI off');
            forceMicStop();
        }
    }, 30000);
}

function micUiOff() {
    isRecording = false;
    clearTimeout(micSafetyTimer);
    micSafetyTimer = null;
    micBtn.classList.remove('mic-recording', 'bg-[#d97757]', 'text-white');
    micBtn.classList.add('text-gray-400');
    if (micResumeWakeOnEnd && handsFreeEnabled && wakeRecognition) {
        try { wakeRecognition.start(); } catch(_) {}
    }
    micResumeWakeOnEnd = false;
}

async function forceMicStop() {
    // Try every cleanup path; never leave UI hanging
    if (nativeSR) {
        try { await nativeSR.stop(); } catch(_) {}
    }
    if (recognition) {
        try { recognition.abort(); } catch(_) {}
        try { recognition.stop(); } catch(_) {}
    }
    micUiOff();
}

async function setupVoice() {
    // Prefer native Capacitor speech recognition (works in WebView on Android)
    if (inCapacitor && window.Capacitor.Plugins && window.Capacitor.Plugins.SpeechRecognition) {
        nativeSR = window.Capacitor.Plugins.SpeechRecognition;
        try {
            const av = await nativeSR.available();
            if (!av || !av.available) { nativeSR = null; }
        } catch(_) { nativeSR = null; }
    }

    if (nativeSR) {
        // Listeners for live updates and state changes (run after permission grant)
        try {
            await nativeSR.addListener('partialResults', (data) => {
                let text = '';
                if (data && Array.isArray(data.matches) && data.matches.length) text = data.matches[0];
                else if (data && Array.isArray(data.value) && data.value.length) text = data.value[0];
                if (text) {
                    input.value = text;
                    autoResize(input);
                }
            });
            await nativeSR.addListener('listeningState', (data) => {
                const status = data && (data.status || data.value || data.state);
                if (status === 'stopped' || status === false || status === 'inactive') {
                    micUiOff();
                }
            });
        } catch(e) { console.warn('SR listener err:', e); }
        return;
    }

    // Web fallback (works in browsers, may not in Capacitor WebView)
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) { micBtn.style.display = 'none'; return; }
    recognition = new SR();
    recognition.lang = 'tr-TR';
    recognition.continuous = false;
    recognition.interimResults = true;
    recognition.onresult = (e) => {
        let text = '';
        for (let i = 0; i < e.results.length; i++) text += e.results[i][0].transcript;
        input.value = text;
        autoResize(input);
    };
    recognition.onend = () => micUiOff();
    recognition.onerror = () => micUiOff();
}

async function toggleMic() {
    // Native (Capacitor plugin) path
    if (nativeSR) {
        if (isRecording) {
            await forceMicStop();
            return;
        }
        try {
            // Permission gate
            let perm;
            try { perm = await nativeSR.checkPermissions(); } catch(_) { perm = null; }
            if (!perm || perm.speechRecognition !== 'granted') {
                const r = await nativeSR.requestPermissions();
                if (!r || r.speechRecognition !== 'granted') {
                    toast('Mikrofon izni verilmedi');
                    return;
                }
            }

            // Pause hands-free if active (shares the same mic)
            if (handsFreeEnabled && wakeRecognition) {
                try { wakeRecognition.stop(); } catch(_) {}
                micResumeWakeOnEnd = true;
            }

            micUiOn();
            if (navigator.vibrate) navigator.vibrate(15);

            // start() resolves when recognition naturally stops (final results)
            // We don't await — partialResults handles live UI; final result also lands in partials
            nativeSR.start({
                language: 'tr-TR',
                maxResults: 1,
                partialResults: true,
                popup: false,
            }).then((result) => {
                // Some plugin versions emit final results here
                if (result) {
                    let text = '';
                    if (Array.isArray(result.matches) && result.matches.length) text = result.matches[0];
                    else if (Array.isArray(result.value) && result.value.length) text = result.value[0];
                    if (text) { input.value = text; autoResize(input); }
                }
                micUiOff();
            }).catch((err) => {
                console.warn('SR start error:', err);
                micUiOff();
            });
        } catch(e) {
            console.warn('mic error:', e);
            toast('Mikrofon başlatılamadı');
            micUiOff();
        }
        return;
    }

    // Web fallback
    if (!recognition) return;
    if (isRecording) {
        try { recognition.stop(); } catch(_) {}
        micUiOff();
        return;
    }
    if (handsFreeEnabled && wakeRecognition) {
        try { wakeRecognition.stop(); } catch(_) {}
        micResumeWakeOnEnd = true;
    }
    try {
        recognition.start();
        micUiOn();
    } catch(e) {
        console.warn('web mic err:', e);
        micUiOff();
    }
}

// ============ TTS ============
function loadTTSVoices() {
    const sel = $('tts-voice');
    if (!sel || !window.speechSynthesis) return;
    const voices = speechSynthesis.getVoices();
    const tr = voices.filter(v => v.lang.startsWith('tr'));
    const others = voices.filter(v => !v.lang.startsWith('tr'));
    sel.innerHTML = '<option value="">Otomatik</option>' +
        tr.map(v => `<option value="${v.name}" ${v.name === ttsVoiceName ? 'selected' : ''}>🇹🇷 ${v.name}</option>`).join('') +
        '<optgroup label="Diğer">' + others.map(v => `<option value="${v.name}" ${v.name === ttsVoiceName ? 'selected' : ''}>${v.name} (${v.lang})</option>`).join('') + '</optgroup>';
}

function setTTSVoice(name) {
    ttsVoiceName = name;
    localStorage.setItem('tts_voice', name);
}

function toggleTTS(enabled) {
    ttsEnabled = enabled;
    localStorage.setItem('tts_enabled', enabled ? '1' : '0');
    if (!enabled) speechSynthesis.cancel();
}

function speakChunk(text) {
    if (!ttsEnabled || !text.trim()) return;
    if (!('speechSynthesis' in window)) return;
    const u = new SpeechSynthesisUtterance(text);
    u.lang = 'tr-TR';
    if (ttsVoiceName) {
        const v = speechSynthesis.getVoices().find(x => x.name === ttsVoiceName);
        if (v) u.voice = v;
    }
    u.rate = 1.05;
    u.pitch = 1;
    speechSynthesis.speak(u);
}

function flushSpeech(force = false) {
    if (!ttsEnabled) { currentSpeechBuffer = ''; return; }
    const text = currentSpeechBuffer;
    if (!text) return;
    const sentenceEnd = text.search(/[.!?]\s|\n\n/);
    if (force || sentenceEnd > 30) {
        let cut = force ? text.length : sentenceEnd + 2;
        const piece = text.slice(0, cut);
        currentSpeechBuffer = text.slice(cut);
        speakChunk(piece);
    }
}

// ============ HANDS-FREE / WAKE WORD ============
function setupHandsFree() {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) return;
    wakeRecognition = new SR();
    wakeRecognition.lang = 'tr-TR';
    wakeRecognition.continuous = true;
    wakeRecognition.interimResults = true;

    wakeRecognition.onresult = (e) => {
        for (let i = e.resultIndex; i < e.results.length; i++) {
            const result = e.results[i];
            const text = result[0].transcript.toLowerCase().trim();

            if (!isInCommandMode) {
                if (/(klod|claude|claud)\b/.test(text)) {
                    enterCommandMode();
                }
            } else {
                commandBuffer = text.replace(/^(klod|claude|claud)/i, '').trim();
                clearTimeout(commandTimer);
                if (result.isFinal) {
                    finishCommand();
                } else {
                    commandTimer = setTimeout(finishCommand, 1500);
                }
            }
        }
    };
    wakeRecognition.onend = () => {
        if (handsFreeEnabled) {
            try { wakeRecognition.start(); } catch(_) {}
        }
    };
    wakeRecognition.onerror = (e) => {
        console.warn('wake mic err:', e.error);
    };
}

function toggleHandsFree(enabled) {
    handsFreeEnabled = enabled;
    const status = $('handsfree-status');
    if (enabled) {
        if (!wakeRecognition) setupHandsFree();
        try { wakeRecognition.start(); } catch(_) {}
        status.classList.remove('hidden');
        requestWakeLock();
    } else {
        if (wakeRecognition) try { wakeRecognition.stop(); } catch(_) {}
        status.classList.add('hidden');
        document.body.classList.remove('listening-wake');
        if (!wakeLockShouldBeOn()) releaseWakeLock();
    }
}

function enterCommandMode() {
    isInCommandMode = true;
    document.body.classList.add('listening-wake');
    if (navigator.vibrate) navigator.vibrate(80);
    commandBuffer = '';
}

function finishCommand() {
    if (!isInCommandMode) return;
    isInCommandMode = false;
    document.body.classList.remove('listening-wake');
    clearTimeout(commandTimer);
    const cmd = commandBuffer.trim();
    if (cmd && cmd.length > 2) {
        input.value = cmd;
        send();
    }
    commandBuffer = '';
}

// ============ WAKE LOCK (ekran sönmesin) ============
let wakeLock = null;

async function requestWakeLock() {
    if (!('wakeLock' in navigator)) return;
    try {
        if (wakeLock && !wakeLock.released) return;
        wakeLock = await navigator.wakeLock.request('screen');
        wakeLock.addEventListener('release', () => { wakeLock = null; });
    } catch (e) {
        console.warn('wake lock failed:', e);
    }
}

async function releaseWakeLock() {
    try {
        if (wakeLock && !wakeLock.released) await wakeLock.release();
    } catch (_) {}
    wakeLock = null;
}

// Re-acquire wake lock when page becomes visible again
document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible' && wakeLockShouldBeOn()) {
        requestWakeLock();
    }
});

function wakeLockShouldBeOn() {
    // Active in: streaming chat, screen streaming, hands-free, or remote mode open
    return isStreaming || screenStreaming || handsFreeEnabled
        || !$('remote-mode').classList.contains('hidden');
}

// ============ NOTIFICATIONS ============
function getLocalNotif() {
    if (inCapacitor && window.Capacitor.Plugins && window.Capacitor.Plugins.LocalNotifications) {
        return window.Capacitor.Plugins.LocalNotifications;
    }
    return null;
}

async function ensureNotifPermission(force = false) {
    const LN = getLocalNotif();
    if (LN) {
        try {
            const status = await LN.checkPermissions();
            if (status.display !== 'granted' || force) {
                const result = await LN.requestPermissions();
                if (result.display === 'granted') toast('Bildirim izni verildi');
                else if (force) toast('Bildirim izni reddedildi');
            } else if (force) {
                toast('Bildirim izni zaten açık');
            }
            return;
        } catch(e) {
            console.warn('LN perm error:', e);
        }
    }
    // Web fallback
    if (!('Notification' in window)) {
        if (force) toast('Bu cihazda bildirim desteklenmiyor');
        return;
    }
    if (Notification.permission === 'default' || force) {
        try {
            const r = await Notification.requestPermission();
            if (force) toast(r === 'granted' ? 'Bildirim izni verildi' : 'Bildirim izni reddedildi');
        } catch(_) {}
    } else if (force && Notification.permission === 'granted') {
        toast('Bildirim izni zaten açık');
    }
}

async function notify(title, body) {
    const LN = getLocalNotif();
    if (LN) {
        try {
            const status = await LN.checkPermissions();
            if (status.display !== 'granted') return;
            await LN.schedule({
                notifications: [{
                    title,
                    body,
                    id: Date.now() % 2147483647,
                    schedule: { at: new Date(Date.now() + 100) },
                }],
            });
            return;
        } catch(_) {}
    }
    // Web fallback
    if (!('Notification' in window) || Notification.permission !== 'granted') return;
    if (document.visibilityState === 'visible') return;
    try { new Notification(title, { body, icon: '/static/icon-192.png' }); } catch(_) {}
}

// ============ SEND ============
async function send() {
    if (isStreaming) {
        if (abortController) abortController.abort();
        return;
    }
    const text = input.value.trim();
    if (!text && attachedFiles.length === 0) return;

    // If editing, replace the message first
    const editingId = sendBtn.dataset.editing;
    if (editingId) {
        try {
            await fetch('/messages/' + editingId, {
                method: 'PUT',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ content: text }),
            });
        } catch(_) {}
        delete sendBtn.dataset.editing;
        sendBtn.title = '';
        if (currentConvId) await loadConversation(currentConvId);
    }

    isStreaming = true;
    sendBtn.disabled = false;
    $('send-icon').classList.add('hidden');
    $('stop-icon').classList.remove('hidden');
    requestWakeLock();

    const userText = text || '(Dosya yüklendi)';
    const filesToSend = [...attachedFiles];
    input.value = '';
    autoResize(input);
    if (!editingId) addUserMsg(userText + (filesToSend.length ? '\n📎 ' + filesToSend.map(f => f.name).join(', ') : ''));
    clearAttached();

    const aiWrap = createAiContainer();
    const startTime = Date.now();
    currentSpeechBuffer = '';

    abortController = new AbortController();

    try {
        const res = await fetch('/chat', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ message: text, conversation_id: currentConvId, attached_files: filesToSend, model: modelPref }),
            signal: abortController.signal,
        });
        if (!res.ok) throw new Error('Sunucu hatası: ' + res.status);

        const reader = res.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';
        while (true) {
            const { done, value } = await reader.read();
            if (done) break;
            buffer += decoder.decode(value, { stream: true });
            const parts = buffer.split('\n\n');
            buffer = parts.pop() || '';
            for (const part of parts) {
                const line = part.trim();
                if (!line.startsWith('data: ')) continue;
                try {
                    const data = JSON.parse(line.slice(6));
                    if (data.type === 'text') {
                        appendText(aiWrap, data.text);
                        currentSpeechBuffer += data.text;
                        flushSpeech(false);
                    }
                    else if (data.type === 'tool') appendTool(aiWrap, data.name, data.input);
                    else if (data.type === 'share') renderShareCard(aiWrap, data);
                    else if (data.type === 'error') appendText(aiWrap, '\n\n**Hata:** ' + data.message);
                    else if (data.type === 'conversation_id') setCurrentConv(data.id);
                    else if (data.type === 'title') convTitleEl.textContent = data.title;
                    else if (data.type === 'model') $('stat-model').textContent = fmtModel(data.model);
                } catch(_) {}
            }
        }
        flushSpeech(true);
    } catch(e) {
        if (e.name === 'AbortError') {
            appendText(aiWrap, '\n\n_(Yanıt durduruldu)_');
        } else {
            appendText(aiWrap, '\n\n**Bağlantı hatası:** ' + e.message);
        }
    }

    const indicator = aiWrap.querySelector('.typing-indicator');
    if (indicator) indicator.remove();

    isStreaming = false;
    sendBtn.disabled = false;
    abortController = null;
    $('send-icon').classList.remove('hidden');
    $('stop-icon').classList.add('hidden');
    if (!wakeLockShouldBeOn()) releaseWakeLock();

    if ((Date.now() - startTime) / 1000 > 5) notify('Claude Kontrol', 'İşlemin tamamlandı');
    loadStats();

    // Show smart follow-up suggestions
    const aiTextEl = aiWrap.querySelector('.ai-text');
    const aiText = aiTextEl ? aiTextEl.dataset.raw : '';
    showFollowups(generateFollowups(aiText));

    input.focus();
}

// ============ STATS ============
function fmtNum(n) {
    if (n >= 1e6) return (n / 1e6).toFixed(1) + 'M';
    if (n >= 1000) return (n / 1000).toFixed(1) + 'k';
    return String(n);
}
function fmtModel(m) {
    if (!m || m === '—') return '—';
    return m.replace(/^claude-/, '').replace(/-2\d{6,}$/, '').replace(/-(\d+)-(\d+)$/, ' $1.$2');
}
async function loadStats() {
    try {
        const res = await fetch('/stats');
        if (!res.ok) return;
        const s = await res.json();
        // User preference takes precedence; otherwise show the actual last-used model
        $('stat-model').textContent = fmtModel(modelPref || s.model);
        $('stat-5h').textContent = `${s.window_5h.messages} mesaj`;
        $('stat-today').textContent = `${fmtNum(s.today.input_tokens + s.today.output_tokens)} tok`;
        $('stat-all').textContent = `${s.all_time.messages} msj · ${fmtNum(s.all_time.input_tokens + s.all_time.output_tokens)} tok`;
        $('stat-window-start').textContent = s.window_5h.first_at ? new Date(s.window_5h.first_at + 'Z').toLocaleTimeString('tr-TR', {hour:'2-digit', minute:'2-digit'}) : '—';
        $('stat-5h-tokens').textContent = fmtNum(s.window_5h.input_tokens + s.window_5h.output_tokens);
        $('stat-5h-cost').textContent = '$' + (s.window_5h.cost_usd || 0).toFixed(3);
        $('stat-convs').textContent = s.all_time.conversations || 0;
    } catch(_) {}
}
function toggleStatsDetail() { $('stats-detail').classList.toggle('hidden'); }

// ============ SHEET (Macros + Settings only) ============
function openSheet(tab) {
    sheet.classList.remove('sheet-closed');
    sheetOverlay.classList.remove('hidden');
    switchSheetTab(tab || 'macros');
}
function closeSheet() {
    sheet.classList.add('sheet-closed');
    sheetOverlay.classList.add('hidden');
}
function switchSheetTab(tab) {
    document.querySelectorAll('.sheet-tab').forEach(b => {
        if (b.dataset.tab === tab) {
            b.classList.add('bg-[#1f1f1f]', 'text-white');
            b.classList.remove('text-gray-400');
        } else {
            b.classList.remove('bg-[#1f1f1f]', 'text-white');
            b.classList.add('text-gray-400');
        }
    });
    document.querySelectorAll('.sheet-panel').forEach(p => {
        p.classList.toggle('hidden', p.dataset.panel !== tab);
        p.classList.toggle('flex', p.dataset.panel === tab);
    });

    if (tab === 'settings') {
        loadTTSVoices();
        switchSettingsSub('appearance');
    } else if (tab === 'macros') {
        loadMacros();
    }
}

// ============ FULLSCREEN REMOTE MODE ============
function openRemote() {
    const remote = $('remote-mode');
    remote.classList.remove('hidden');
    remote.classList.add('flex');
    moveScreenTo('remote-screen-slot');
    if (!screenStreaming) startScreenStream();
    if (!screenInfo) loadScreenInfo();
    applyScreenInteractiveUI();
}

function closeRemote() {
    const remote = $('remote-mode');
    remote.classList.add('hidden');
    remote.classList.remove('flex');
    stopScreenStream();
    screenInteractive = false;
    // Close keyboard too
    $('remote-keyboard').classList.add('hidden');
    $('remote-kbd-toggle-label').textContent = 'Klavye';
}

function toggleRemoteKeyboard() {
    const kbd = $('remote-keyboard');
    const label = $('remote-kbd-toggle-label');
    const wrap = $('trackpad-screen-wrap');
    const trackpad = $('trackpad');
    const isNowHidden = kbd.classList.toggle('hidden');
    if (!isNowHidden) {
        // Keyboard opened — shrink screen and trackpad to make room
        if (wrap) wrap.style.height = '30vh';
        if (trackpad) trackpad.style.maxHeight = '10vh';
        label.textContent = 'Klavye ▾';
    } else {
        // Keyboard closed — restore full sizes
        if (wrap) wrap.style.height = '52vh';
        if (trackpad) trackpad.style.maxHeight = '';
        label.textContent = 'Klavye';
    }
    if (navigator.vibrate) navigator.vibrate(10);
}

// ============ LIVE SCREEN ============
function ensureScreenImg() {
    if (screenImg) return screenImg;
    screenImg = document.createElement('img');
    screenImg.id = 'screen-img';
    screenImg.className = 'w-full h-full object-contain';
    screenImg.alt = 'Bekliyor...';
    screenImg.style.touchAction = 'none';
    setupInteractiveScreen(screenImg);
    return screenImg;
}

function moveScreenTo(slotId) {
    const img = ensureScreenImg();
    const slot = $(slotId);
    if (slot && img.parentElement !== slot) slot.appendChild(img);
}

function startScreenStream() {
    if (screenStreaming) return;
    const img = ensureScreenImg();
    const fpsEl = $('screen-fps');
    const fps = (fpsEl && fpsEl.value) || 6;
    img.src = `/screen-stream?fps=${fps}&t=${Date.now()}`;
    if ($('screen-toggle')) $('screen-toggle').textContent = '⏸️ Durdur';
    if ($('screen-status')) $('screen-status').textContent = 'Yayında';
    screenStreaming = true;
    requestWakeLock();
}

function stopScreenStream() {
    if (!screenStreaming) return;
    if (screenImg) screenImg.src = '';
    if ($('screen-toggle')) $('screen-toggle').textContent = '▶️ Başlat';
    if ($('screen-status')) $('screen-status').textContent = 'Durduruldu';
    screenStreaming = false;
    if (!wakeLockShouldBeOn()) releaseWakeLock();
}

function toggleScreenStream() {
    if (screenStreaming) stopScreenStream();
    else startScreenStream();
}

function restartScreenStream() {
    if (screenStreaming) { stopScreenStream(); startScreenStream(); }
}

function applyScreenInteractiveUI() {
    const btn = $('screen-interactive-toggle');
    const wrap = $('trackpad-screen-wrap');
    if (!btn || !wrap) return;
    if (screenInteractive) {
        btn.textContent = '👆 Aktif';
        btn.style.background = 'rgba(217, 119, 87, 0.85)';
        btn.style.color = 'white';
        wrap.classList.add('screen-interactive');
    } else {
        btn.textContent = '👆 Off';
        btn.style.background = 'rgba(0,0,0,0.45)';
        btn.style.color = 'rgba(255,255,255,0.65)';
        wrap.classList.remove('screen-interactive');
    }
}

function toggleScreenInteractive() {
    screenInteractive = !screenInteractive;
    if (navigator.vibrate) navigator.vibrate(15);
    applyScreenInteractiveUI();
}

async function loadScreenInfo() {
    try {
        const res = await fetch('/screen-info');
        if (res.ok) screenInfo = await res.json();
    } catch(_) {}
}

// Interactive screen - tap to click at exact PC pixel
function setupInteractiveScreen(img) {
    let touches = {};
    let startTime = 0;
    let didMove = false;
    let maxFingers = 0;
    let isDragging = false;
    let imgRect = null;
    let pendingScrollX = 0, pendingScrollY = 0;
    let scrollRaf = null;
    // Drag move_to coalescing — phones fire touchmove at 120Hz; without
    // RAF coalescing every event becomes a WS packet, which floods cellular
    // links. Keep only the latest target position per animation frame.
    let pendingMoveTo = null;
    let moveRaf = null;

    function flushScroll() {
        scrollRaf = null;
        if (Math.abs(pendingScrollX) >= 1 || Math.abs(pendingScrollY) >= 1) {
            ctrlSend({ type: 'scroll', dy: Math.round(pendingScrollY), dx: Math.round(pendingScrollX) });
            pendingScrollX = 0; pendingScrollY = 0;
        }
    }
    function scheduleFlushScroll() {
        if (scrollRaf == null) scrollRaf = requestAnimationFrame(flushScroll);
    }
    function flushMoveTo() {
        moveRaf = null;
        if (pendingMoveTo) {
            ctrlSend({ type: 'move_to', x: pendingMoveTo.x, y: pendingMoveTo.y });
            pendingMoveTo = null;
        }
    }
    function scheduleMoveTo(x, y) {
        pendingMoveTo = { x, y };
        if (moveRaf == null) moveRaf = requestAnimationFrame(flushMoveTo);
    }

    function toScreen(clientX, clientY) {
        if (!imgRect || !screenInfo) return null;
        const x = (clientX - imgRect.left) / imgRect.width * screenInfo.width;
        const y = (clientY - imgRect.top) / imgRect.height * screenInfo.height;
        return {
            x: Math.max(0, Math.min(screenInfo.width - 1, Math.round(x))),
            y: Math.max(0, Math.min(screenInfo.height - 1, Math.round(y))),
        };
    }

    img.addEventListener('touchstart', (e) => {
        if (!screenInteractive || !screenInfo) return;
        e.preventDefault();
        if (Object.keys(touches).length === 0) {
            imgRect = img.getBoundingClientRect();
            startTime = Date.now();
            didMove = false;
            maxFingers = 0;
            isDragging = false;
        }
        ensureControlWS();
        for (const t of e.changedTouches) {
            touches[t.identifier] = { x: t.clientX, y: t.clientY, sx: t.clientX, sy: t.clientY };
        }
        maxFingers = Math.max(maxFingers, Object.keys(touches).length);
    }, { passive: false });

    img.addEventListener('touchmove', (e) => {
        if (!screenInteractive || !screenInfo) return;
        e.preventDefault();
        const list = e.touches;

        if (list.length === 1) {
            const t = list[0];
            const prev = touches[t.identifier];
            if (!prev) return;
            const total = Math.abs(t.clientX - prev.sx) + Math.abs(t.clientY - prev.sy);
            if (total > 8 && !didMove) {
                didMove = true;
                isDragging = true;
                const start = toScreen(prev.sx, prev.sy);
                if (start) {
                    // First positioning + mouse-down go immediately so the
                    // OS sees the press at the correct location before any
                    // subsequent move events arrive.
                    ctrlSend({ type: 'move_to', x: start.x, y: start.y });
                    ctrlSend({ type: 'down' });
                }
            }
            if (isDragging) {
                const cur = toScreen(t.clientX, t.clientY);
                if (cur) scheduleMoveTo(cur.x, cur.y);  // RAF-coalesced
            }
            touches[t.identifier].x = t.clientX;
            touches[t.identifier].y = t.clientY;
        } else if (list.length >= 2) {
            const t = list[0];
            const prev = touches[t.identifier];
            if (!prev) return;
            const dx = t.clientX - prev.x;
            const dy = t.clientY - prev.y;
            touches[t.identifier].x = t.clientX;
            touches[t.identifier].y = t.clientY;
            const speed = Math.abs(dx) + Math.abs(dy);
            const accel = 1 + Math.min(speed / 8, 3);
            pendingScrollY += dy * 9 * accel;
            pendingScrollX += dx * 9 * accel;
            didMove = true;
            scheduleFlushScroll();
        }
    }, { passive: false });

    img.addEventListener('touchend', (e) => {
        if (!screenInteractive || !screenInfo) return;
        e.preventDefault();
        for (const t of e.changedTouches) delete touches[t.identifier];
        if (Object.keys(touches).length === 0) {
            if (isDragging) {
                // Flush any pending RAF-coalesced move_to so the mouse-up
                // lands at the user's actual final position, not the
                // last-but-one frame's position.
                if (moveRaf != null) { cancelAnimationFrame(moveRaf); flushMoveTo(); }
                ctrlSend({ type: 'up' });
                isDragging = false;
            } else if (!didMove && Date.now() - startTime < 280) {
                const t = e.changedTouches[0];
                const pos = toScreen(t.clientX, t.clientY);
                if (pos) {
                    if (maxFingers >= 2) {
                        ctrlSend({ type: 'right_click_at', x: pos.x, y: pos.y });
                        if (navigator.vibrate) navigator.vibrate(20);
                    } else {
                        ctrlSend({ type: 'click_at', x: pos.x, y: pos.y });
                    }
                }
            }
            maxFingers = 0;
        }
    }, { passive: false });

    img.addEventListener('touchcancel', (e) => {
        for (const t of e.changedTouches) delete touches[t.identifier];
        if (isDragging) { ctrlSend({ type: 'up' }); isDragging = false; }
    });
}

// ============ CONTROL WEBSOCKET ============
let controlWS = null;
let wsReconnectTimer = null;

function ensureControlWS() {
    if (controlWS && (controlWS.readyState === WebSocket.OPEN || controlWS.readyState === WebSocket.CONNECTING)) {
        return controlWS;
    }
    const proto = location.protocol === 'https:' ? 'wss' : 'ws';
    controlWS = new WebSocket(`${proto}://${location.host}/ws/control`);
    controlWS.addEventListener('close', () => {
        clearTimeout(wsReconnectTimer);
        wsReconnectTimer = setTimeout(() => { controlWS = null; }, 1000);
    });
    controlWS.addEventListener('error', () => {});
    return controlWS;
}

// Binary opcodes — must mirror app.py's _OP_* constants
const OP = {
    move: 0x01, click: 0x02, right_click: 0x03, double_click: 0x04,
    down: 0x05, up: 0x06, scroll: 0x07,
    click_at: 0x08, right_click_at: 0x09, double_click_at: 0x0A, move_to: 0x0B,
};

function packBinary(msg) {
    const t = msg.type;
    const op = OP[t];
    if (op == null) return null;  // not a binary op (text, key, hotkey)
    if (t === 'click' || t === 'right_click' || t === 'double_click') {
        return new Uint8Array([op]).buffer;
    }
    if (t === 'down' || t === 'up') {
        return new Uint8Array([op, msg.button === 'right' ? 1 : 0]).buffer;
    }
    if (t === 'move' || t === 'scroll') {
        const buf = new ArrayBuffer(5);
        const v = new DataView(buf);
        v.setUint8(0, op);
        // clamp into int16 range
        const a = Math.max(-32767, Math.min(32767, (t === 'scroll' ? (msg.dy | 0) : (msg.dx | 0))));
        const b = Math.max(-32767, Math.min(32767, (t === 'scroll' ? (msg.dx | 0) : (msg.dy | 0))));
        v.setInt16(1, a, true);
        v.setInt16(3, b, true);
        return buf;
    }
    if (t === 'click_at' || t === 'right_click_at' || t === 'double_click_at' || t === 'move_to') {
        const buf = new ArrayBuffer(9);
        const v = new DataView(buf);
        v.setUint8(0, op);
        v.setInt32(1, msg.x | 0, true);
        v.setInt32(5, msg.y | 0, true);
        return buf;
    }
    return null;
}

function ctrlSend(msg) {
    const ws = ensureControlWS();
    const payload = packBinary(msg) || JSON.stringify(msg);  // binary if possible, else JSON
    const sendNow = () => { try { ws.send(payload); } catch(_) {} };
    if (ws.readyState === WebSocket.OPEN) {
        sendNow();
    } else if (ws.readyState === WebSocket.CONNECTING) {
        ws.addEventListener('open', sendNow, { once: true });
    } else {
        // HTTP fallback (uses JSON only)
        if (msg.type === 'key' || msg.type === 'hotkey' || msg.type === 'text') {
            fetch('/keyboard', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(msg) }).catch(()=>{});
        } else {
            const action = msg.type === 'click' ? 'click' : msg.type;
            fetch('/mouse', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ action, ...msg }) }).catch(()=>{});
        }
    }
}

// ============ MOUSE / KEYBOARD HELPERS ============
function mouse(action, extra = {}) {
    if (action === 'right_click') ctrlSend({ type: 'right_click' });
    else if (action === 'click') ctrlSend({ type: 'click' });
    else if (action === 'down') ctrlSend({ type: 'down', button: extra.button || 'left' });
    else if (action === 'up') ctrlSend({ type: 'up', button: extra.button || 'left' });
    else if (action === 'scroll') ctrlSend({ type: 'scroll', amount: extra.amount });
    else if (action === 'move') ctrlSend({ type: 'move', dx: extra.dx, dy: extra.dy });
}
function sendKey(key) {
    if (navigator.vibrate) navigator.vibrate(15);
    ctrlSend({ type: 'key', key });
}
function sendHotkey(keys) {
    if (navigator.vibrate) navigator.vibrate(15);
    ctrlSend({ type: 'hotkey', hotkey: keys });
}
function sendKeyText() {
    const text = $('kbd-text').value;
    if (!text) return;
    ctrlSend({ type: 'text', text });
    $('kbd-text').value = '';
}

// Trackpad gesture handling — accumulate then flush every animation frame
(function setupTrackpad(){
    const pad = $('trackpad');
    if (!pad) return;
    let touches = {};
    let pendingDx = 0, pendingDy = 0;
    let pendingScrollX = 0, pendingScrollY = 0;
    let totalMove = 0;
    let touchStartTime = 0;
    let didMove = false;
    let rafId = null;
    let maxFingers = 0;
    const SPEED = 2.2;
    const SCROLL_SPEED = 9;
    const SCROLL_ACCEL_MAX = 3;

    function flush() {
        rafId = null;
        if (pendingDx !== 0 || pendingDy !== 0) {
            ctrlSend({ type: 'move', dx: Math.round(pendingDx), dy: Math.round(pendingDy) });
            pendingDx = 0; pendingDy = 0;
        }
        if (Math.abs(pendingScrollX) >= 1 || Math.abs(pendingScrollY) >= 1) {
            ctrlSend({ type: 'scroll', dy: Math.round(pendingScrollY), dx: Math.round(pendingScrollX) });
            pendingScrollX = 0; pendingScrollY = 0;
        }
    }
    function scheduleFlush() {
        if (rafId == null) rafId = requestAnimationFrame(flush);
    }

    function onStart(e) {
        e.preventDefault();
        pad.classList.add('trackpad-active');
        if (Object.keys(touches).length === 0) {
            touchStartTime = Date.now();
            didMove = false;
            totalMove = 0;
            maxFingers = 0;
        }
        ensureControlWS();
        for (const t of e.changedTouches) {
            touches[t.identifier] = { x: t.clientX, y: t.clientY };
        }
        maxFingers = Math.max(maxFingers, Object.keys(touches).length);
    }
    function onMove(e) {
        e.preventDefault();
        const list = e.touches;
        if (list.length === 1) {
            const t = list[0];
            const prev = touches[t.identifier];
            if (!prev) return;
            const dx = t.clientX - prev.x;
            const dy = t.clientY - prev.y;
            touches[t.identifier] = { x: t.clientX, y: t.clientY };
            const adx = Math.abs(dx), ady = Math.abs(dy);
            const accel = 1 + Math.min((adx + ady) / 12, 2.5);
            pendingDx += dx * SPEED * accel;
            pendingDy += dy * SPEED * accel;
            totalMove += adx + ady;
            if (totalMove > 6) didMove = true;
            scheduleFlush();
        } else if (list.length >= 2) {
            const t = list[0];
            const prev = touches[t.identifier];
            if (!prev) return;
            const dx = t.clientX - prev.x;
            const dy = t.clientY - prev.y;
            touches[t.identifier] = { x: t.clientX, y: t.clientY };
            const speed = Math.abs(dx) + Math.abs(dy);
            const accel = 1 + Math.min(speed / 8, SCROLL_ACCEL_MAX);
            pendingScrollY += dy * SCROLL_SPEED * accel;
            pendingScrollX += dx * SCROLL_SPEED * accel;
            didMove = true;
            scheduleFlush();
        }
    }
    function onEnd(e) {
        e.preventDefault();
        for (const t of e.changedTouches) delete touches[t.identifier];
        if (Object.keys(touches).length === 0) {
            pad.classList.remove('trackpad-active');
            if (rafId == null) flush();
            const duration = Date.now() - touchStartTime;
            if (!didMove && duration < 280) {
                if (maxFingers >= 2) {
                    ctrlSend({ type: 'right_click' });
                    if (navigator.vibrate) navigator.vibrate(20);
                } else {
                    ctrlSend({ type: 'click' });
                }
            }
            maxFingers = 0;
        }
    }
    pad.addEventListener('touchstart', onStart, { passive: false });
    pad.addEventListener('touchmove', onMove, { passive: false });
    pad.addEventListener('touchend', onEnd, { passive: false });
    pad.addEventListener('touchcancel', onEnd, { passive: false });
})();

// ============ PWA ============
if ('serviceWorker' in navigator) {
    window.addEventListener('load', () => navigator.serviceWorker.register('/sw.js').catch(()=>{}));
}
let deferredPrompt = null;
window.addEventListener('beforeinstallprompt', (e) => {
    e.preventDefault();
    deferredPrompt = e;
    $('install-btn').classList.remove('hidden');
});
async function installApp() {
    if (!deferredPrompt) return;
    deferredPrompt.prompt();
    await deferredPrompt.userChoice;
    $('install-btn').classList.add('hidden');
    deferredPrompt = null;
}

// ============ CAPACITOR NATIVE BRIDGE ============
// When app is wrapped in Capacitor (Android/iOS), prefer native plugins for better UX.
// In a regular browser, fall back to Web APIs gracefully.
const inCapacitor = !!(window.Capacitor && window.Capacitor.isNativePlatform && window.Capacitor.isNativePlatform());

async function nativeShare(data) {
    if (inCapacitor && window.Capacitor.Plugins && window.Capacitor.Plugins.Share) {
        try { await window.Capacitor.Plugins.Share.share(data); return true; } catch(_) { return false; }
    }
    if (navigator.share) {
        try { await navigator.share(data); return true; } catch(_) { return false; }
    }
    return false;
}

async function nativeHaptic(ms = 20) {
    if (inCapacitor && window.Capacitor.Plugins && window.Capacitor.Plugins.Haptics) {
        try { await window.Capacitor.Plugins.Haptics.impact({ style: 'Medium' }); return; } catch(_) {}
    }
    if (navigator.vibrate) navigator.vibrate(ms);
}

async function setupCapacitorPush() {
    if (!inCapacitor || !window.Capacitor.Plugins || !window.Capacitor.Plugins.PushNotifications) return;
    const Push = window.Capacitor.Plugins.PushNotifications;
    try {
        let perm = await Push.checkPermissions();
        if (perm.receive !== 'granted') {
            perm = await Push.requestPermissions();
        }
        if (perm.receive === 'granted') {
            await Push.register();
            Push.addListener('registration', (token) => {
                console.log('FCM token:', token.value);
                fetch('/push/register', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ token: token.value, platform: 'android' }),
                }).catch(()=>{});
            });
            Push.addListener('pushNotificationReceived', (n) => {
                console.log('Push received:', n);
            });
        }
    } catch (e) {
        console.warn('push setup failed:', e);
    }
}

async function setupCapacitorStatusBar() {
    if (!inCapacitor || !window.Capacitor.Plugins || !window.Capacitor.Plugins.StatusBar) return;
    const SB = window.Capacitor.Plugins.StatusBar;
    try {
        // Critical: webview shouldn't extend behind the system status bar
        await SB.setOverlaysWebView({ overlay: false });
        await SB.setBackgroundColor({ color: currentTheme === 'light' ? '#faf9f6' : '#0a0a0a' });
        await SB.setStyle({ style: currentTheme === 'light' ? 'LIGHT' : 'DARK' });
    } catch(_) {}
}

async function setupCapacitorBackButton() {
    if (!inCapacitor || !window.Capacitor.Plugins || !window.Capacitor.Plugins.App) return;
    const App = window.Capacitor.Plugins.App;
    try {
        App.addListener('backButton', (e) => {
            // Back button: prefer to close any open layer instead of exiting
            if (!$('remote-mode').classList.contains('hidden')) { closeRemote(); return; }
            if (!sheet.classList.contains('sheet-closed')) { closeSheet(); return; }
            if (!sidebar.classList.contains('sidebar-closed')) { closeSidebar(); return; }
            if (!$('msg-menu').classList.contains('hidden')) { closeMsgMenu(); return; }
            if (!$('macro-editor').classList.contains('hidden')) { closeMacroEditor(); return; }
            // Don't exit — let user use home button to leave; canGoBack=false otherwise
            if (e && e.canGoBack) {
                history.back();
            }
        });
    } catch(_) {}
}

// ============ INIT ============
function applySettings() {
    $('setting-tts').checked = ttsEnabled;
}

setupVoice();
ensureNotifPermission();
loadStats();
applySettings();
renderQuickChips();
loadScreenInfo();
applyTheme(currentTheme);
applyFontSize(currentFontSize);
applyModelPref(modelPref);
loadMacros();

// Capacitor native integrations (no-op in browser)
setupCapacitorPush();
setupCapacitorStatusBar();
setupCapacitorBackButton();

if ('speechSynthesis' in window) {
    speechSynthesis.onvoiceschanged = loadTTSVoices;
    loadTTSVoices();
}

// Pre-warm the control WebSocket. Otherwise the first tap on the trackpad
// or interactive screen pays for TLS + WS handshake (~200-400ms over
// Tailscale Funnel cellular). Idle-callback so it doesn't compete with
// initial render. Also re-warm on tab-foreground since phone backgrounding
// closes the socket.
(function preconnectControlWS() {
    const fire = () => { try { ensureControlWS(); } catch(_) {} };
    if ('requestIdleCallback' in window) {
        requestIdleCallback(fire, { timeout: 1500 });
    } else {
        setTimeout(fire, 800);
    }
    document.addEventListener('visibilitychange', () => {
        if (document.visibilityState === 'visible') fire();
    });
})();

(async function autoload() {
    if (!currentConvId) return;
    try { await loadConversation(currentConvId); }
    catch(e) { setCurrentConv(null); }
})();
