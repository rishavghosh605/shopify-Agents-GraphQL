// API Configuration
// When running via Docker (port 8080), use nginx proxy (empty base)
// When running locally without Docker, use Rails directly
const API_BASE = window.location.port === '8080' ? '' : 'http://localhost:3000';
const AI_SERVICE_BASE = window.location.port === '8080' ? '' : 'http://localhost:8000';

// State
let currentShop = null;
let sessionId = null;
let conversationHistory = [];

// DOM Elements
const connectSection = document.getElementById('connect-section');
const questionSection = document.getElementById('question-section');
const responseSection = document.getElementById('response-section');
const historySection = document.getElementById('history-section');
const shopDomainInput = document.getElementById('shop-domain');
const connectBtn = document.getElementById('connect-btn');
const connectionStatus = document.getElementById('connection-status');
const connectedShop = document.getElementById('connected-shop');
const disconnectBtn = document.getElementById('disconnect-btn');
const clearSessionBtn = document.getElementById('clear-session-btn');
const clearCacheBtn = document.getElementById('clear-cache-btn');
const clearHistoryBtn = document.getElementById('clear-history-btn');
const questionInput = document.getElementById('question-input');
const askBtn = document.getElementById('ask-btn');
const loading = document.getElementById('loading');
const responseContent = document.getElementById('response-content');
const intentBadge = document.getElementById('intent-badge');
const confidenceBadge = document.getElementById('confidence-badge');
const answerDiv = document.getElementById('answer');
const historyList = document.getElementById('history-list');

// Initialize
document.addEventListener('DOMContentLoaded', () => {
    checkUrlParams();
    loadSavedStore();
    setupEventListeners();
});

function checkUrlParams() {
    const params = new URLSearchParams(window.location.search);
    const shop = params.get('shop');
    const connected = params.get('connected');
    const error = params.get('error');

    if (error) {
        showStatus(`Connection failed: ${decodeURIComponent(error)}`, 'error');
        window.history.replaceState({}, document.title, window.location.pathname);
    } else if (shop && connected === 'true') {
        saveStore(shop);
        showConnected(shop);
        showStatus('Successfully connected to Shopify!', 'success');
        window.history.replaceState({}, document.title, window.location.pathname);
    }
}

function loadSavedStore() {
    const savedShop = localStorage.getItem('shopify_shop');
    if (savedShop) {
        showConnected(savedShop);
    }
    // Load conversation history from localStorage
    const savedHistory = localStorage.getItem('shopify_conversation_history');
    if (savedHistory) {
        try {
            conversationHistory = JSON.parse(savedHistory);
            renderHistory();
        } catch (e) {
            conversationHistory = [];
        }
    }
}

function saveStore(shop) {
    localStorage.setItem('shopify_shop', shop);
}

function saveHistory() {
    localStorage.setItem('shopify_conversation_history', JSON.stringify(conversationHistory));
}

function clearStore() {
    localStorage.removeItem('shopify_shop');
    localStorage.removeItem('shopify_session_id');
    localStorage.removeItem('shopify_conversation_history');
    currentShop = null;
    sessionId = null;
    conversationHistory = [];
}

function setupEventListeners() {
    connectBtn.addEventListener('click', handleConnect);
    disconnectBtn.addEventListener('click', handleDisconnect);
    askBtn.addEventListener('click', handleAskQuestion);

    // New button handlers
    if (clearSessionBtn) {
        clearSessionBtn.addEventListener('click', handleClearSession);
    }
    if (clearCacheBtn) {
        clearCacheBtn.addEventListener('click', handleClearCache);
    }
    if (clearHistoryBtn) {
        clearHistoryBtn.addEventListener('click', handleClearHistory);
    }

    // Enter key handlers
    shopDomainInput.addEventListener('keypress', (e) => {
        if (e.key === 'Enter') handleConnect();
    });

    questionInput.addEventListener('keypress', (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault();
            handleAskQuestion();
        }
    });

    // Example question buttons
    document.querySelectorAll('.example-btn').forEach(btn => {
        btn.addEventListener('click', () => {
            questionInput.value = btn.textContent;
            questionInput.focus();
        });
    });
}

async function handleConnect() {
    const shop = shopDomainInput.value.trim();

    if (!shop) {
        showStatus('Please enter your store domain', 'error');
        return;
    }

    connectBtn.disabled = true;
    connectBtn.textContent = 'Connecting...';

    try {
        const response = await fetch(`${API_BASE}/auth/shopify?shop=${encodeURIComponent(shop)}`);
        const data = await response.json();

        if (data.auth_url) {
            window.location.href = data.auth_url;
        } else {
            showStatus(data.error || 'Failed to get authorization URL', 'error');
        }
    } catch (error) {
        showStatus('Failed to connect. Please try again.', 'error');
        console.error('Connection error:', error);
    } finally {
        connectBtn.disabled = false;
        connectBtn.textContent = 'Connect to Shopify';
    }
}

async function handleDisconnect() {
    // Clear server-side session and cache before disconnecting
    if (currentShop) {
        try {
            await Promise.all([
                fetch(`${AI_SERVICE_BASE}/conversations/${encodeURIComponent(currentShop)}`, { method: 'DELETE' }),
                fetch(`${AI_SERVICE_BASE}/cache/${encodeURIComponent(currentShop)}`, { method: 'DELETE' })
            ]);
        } catch (e) {
            console.log('Could not clear server data:', e);
        }
    }

    clearStore();
    connectSection.classList.remove('hidden');
    questionSection.classList.add('hidden');
    responseSection.classList.add('hidden');
    historySection.classList.add('hidden');
    shopDomainInput.value = '';
    connectionStatus.className = 'status';
    connectionStatus.textContent = '';
    renderHistory();
}

async function handleClearSession() {
    if (!currentShop) return;

    try {
        const response = await fetch(`${AI_SERVICE_BASE}/conversations/${encodeURIComponent(currentShop)}`, {
            method: 'DELETE'
        });
        if (response.ok) {
            // Generate new session ID
            sessionId = `${currentShop}-${Date.now()}-${Math.random().toString(36).substr(2, 9)}`;
            localStorage.setItem('shopify_session_id', sessionId);
            alert('Session cleared! Starting fresh conversation.');
        }
    } catch (error) {
        console.error('Failed to clear session:', error);
        alert('Failed to clear session');
    }
}

async function handleClearCache() {
    if (!currentShop) return;

    try {
        const response = await fetch(`${AI_SERVICE_BASE}/cache/${encodeURIComponent(currentShop)}`, {
            method: 'DELETE'
        });
        if (response.ok) {
            const data = await response.json();
            alert(data.message || 'Cache cleared!');
        }
    } catch (error) {
        console.error('Failed to clear cache:', error);
        alert('Failed to clear cache');
    }
}

function handleClearHistory() {
    conversationHistory = [];
    saveHistory();
    renderHistory();
}

function showConnected(shop) {
    currentShop = shop;
    connectedShop.textContent = shop;
    connectSection.classList.add('hidden');
    questionSection.classList.remove('hidden');
    saveStore(shop);

    // Generate or restore session ID for conversation continuity
    sessionId = localStorage.getItem('shopify_session_id');
    if (!sessionId) {
        sessionId = `${shop}-${Date.now()}-${Math.random().toString(36).substr(2, 9)}`;
        localStorage.setItem('shopify_session_id', sessionId);
    }

    // Show history section if there's history
    renderHistory();
}

async function handleAskQuestion() {
    const question = questionInput.value.trim();

    if (!question) {
        alert('Please enter a question');
        return;
    }

    if (!currentShop) {
        alert('Please connect your store first');
        return;
    }

    responseSection.classList.remove('hidden');
    loading.classList.remove('hidden');
    responseContent.classList.add('hidden');
    askBtn.disabled = true;
    askBtn.textContent = 'Analyzing...';

    try {
        const requestBody = {
            store_id: currentShop,
            question: question
        };

        // Include session_id for conversation continuity
        if (sessionId) {
            requestBody.session_id = sessionId;
        }

        const response = await fetch(`${API_BASE}/api/v1/questions`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify(requestBody)
        });

        const data = await response.json();

        if (response.ok) {
            // Update session_id from response if provided
            if (data.session_id) {
                sessionId = data.session_id;
                localStorage.setItem('shopify_session_id', sessionId);
            }

            // Track conversation history locally
            conversationHistory.push({
                question: question,
                answer: data.answer,
                intent: data.intent,
                confidence: data.confidence,
                timestamp: new Date().toISOString()
            });
            saveHistory();

            displayResponse(data);
            renderHistory();

            // Clear the input
            questionInput.value = '';
        } else {
            displayError(data.error || 'Failed to analyze question');
        }
    } catch (error) {
        displayError('Failed to connect to the server. Please try again.');
        console.error('Question error:', error);
    } finally {
        askBtn.disabled = false;
        askBtn.textContent = 'Ask Question';
    }
}

function displayResponse(data) {
    loading.classList.add('hidden');
    responseContent.classList.remove('hidden');

    // Intent badge
    intentBadge.textContent = data.intent || 'general';
    intentBadge.className = 'badge intent';

    // Confidence badge
    const confidence = data.confidence || 'medium';
    confidenceBadge.textContent = `${confidence} confidence`;
    confidenceBadge.className = `badge confidence-${confidence}`;
    confidenceBadge.classList.remove('hidden');

    // Query source badge (dynamic vs template)
    let querySourceBadge = document.getElementById('query-source-badge');
    if (!querySourceBadge) {
        querySourceBadge = document.createElement('span');
        querySourceBadge.id = 'query-source-badge';
        confidenceBadge.parentNode.insertBefore(querySourceBadge, confidenceBadge.nextSibling);
    }
    const querySource = data.query_source || 'unknown';
    querySourceBadge.textContent = querySource === 'dynamic' ? '⚡ dynamic' : '📋 template';
    querySourceBadge.className = `badge query-source-${querySource}`;
    querySourceBadge.style.marginLeft = '0.5rem';

    // Answer - render markdown
    answerDiv.innerHTML = renderMarkdown(data.answer);
    answerDiv.style.borderLeftColor = '';
}

function displayError(message) {
    loading.classList.add('hidden');
    responseContent.classList.remove('hidden');

    intentBadge.textContent = 'error';
    intentBadge.className = 'badge';
    intentBadge.style.background = '#ffebee';
    intentBadge.style.color = '#c62828';

    confidenceBadge.classList.add('hidden');
    answerDiv.innerHTML = renderMarkdown(message);
    answerDiv.style.borderLeftColor = '#c62828';
}

function renderHistory() {
    if (!historyList || !historySection) return;

    if (conversationHistory.length === 0) {
        historySection.classList.add('hidden');
        return;
    }

    historySection.classList.remove('hidden');

    // Render in reverse order (newest first)
    const reversedHistory = [...conversationHistory].reverse();

    historyList.innerHTML = reversedHistory.map((item, index) => {
        const time = new Date(item.timestamp).toLocaleString();
        return `
            <div class="history-item">
                <div class="history-question">
                    <strong>Q:</strong> ${escapeHtml(item.question)}
                </div>
                <div class="history-answer markdown-content">
                    <strong>A:</strong> ${renderMarkdown(item.answer)}
                </div>
                <div class="history-meta">
                    <span class="badge intent">${item.intent || 'general'}</span>
                    <span class="badge confidence-${item.confidence || 'medium'}">${item.confidence || 'medium'}</span>
                    <span class="history-time">${time}</span>
                </div>
            </div>
        `;
    }).join('');
}

function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

function renderMarkdown(text) {
    if (!text) return '';

    // Check if marked is available
    if (typeof marked !== 'undefined') {
        // Configure marked for safety
        marked.setOptions({
            breaks: true,      // Convert \n to <br>
            gfm: true,         // GitHub Flavored Markdown
            headerIds: false,  // Don't add IDs to headers
            mangle: false      // Don't mangle email addresses
        });

        try {
            return marked.parse(text);
        } catch (e) {
            console.error('Markdown parsing error:', e);
            return escapeHtml(text);
        }
    }

    // Fallback: basic formatting if marked is not available
    return escapeHtml(text)
        .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
        .replace(/\*(.*?)\*/g, '<em>$1</em>')
        .replace(/`(.*?)`/g, '<code>$1</code>')
        .replace(/\n/g, '<br>');
}

function showStatus(message, type) {
    connectionStatus.textContent = message;
    connectionStatus.className = `status ${type}`;
}
