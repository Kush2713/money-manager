// State Management
let state = {
    accessToken: null,
    userEmail: null,
    transactions: [],
    pagination: { limit: 20, offset: 0, total_records: 0 },
    metrics: {
        total_credits: "0.00",
        total_debits: "0.00",
        net_savings: "0.00",
        projected_savings_pool: "0.00",
        projected_points_pool: 0,
        category_spending: {
            "Food & Dining": "0.00",
            "Travel": "0.00",
            "Salary": "0.00",
            "Miscellaneous": "0.00"
        }
    },
    authMode: 'login' // 'login' or 'register'
};

// API Base Path
const API_BASE = '/api/v1';

// Initialize App
window.addEventListener('DOMContentLoaded', () => {
    // Attempt silent token refresh on startup
    silentTokenRefresh();
});

// Helper Templates for Alert Ingestion Simulator
function useAlertTemplate(type) {
    const textarea = document.getElementById('raw-alert-input');
    const nowStr = getFormattedISTDate();
    
    const templates = {
        uber: `A/c 1234 debited by Rs 300.00 for Uber ride on ${nowStr}. Bal Rs 15000.00`,
        zomato: `You spent Rs.1,500.50 at Zomato. Get 5% cashback on this.`,
        salary: `Rs. 50,000.00 credited to your account for Salary paycheck.`,
        swiggy: `Refund of Rs 250.00 received from Swiggy.`
    };
    
    textarea.value = templates[type] || '';
}

function getFormattedISTDate() {
    const d = new Date();
    // Format: DD-MM-YYYY HH:MM:SS
    const pad = (n) => String(n).padStart(2, '0');
    return `${pad(d.getDate())}-${pad(d.getMonth() + 1)}-${d.getFullYear()} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
}

// Switch Authentication Tabs
function switchAuthTab(mode) {
    state.authMode = mode;
    const tabLogin = document.getElementById('tab-login-btn');
    const tabRegister = document.getElementById('tab-register-btn');
    const submitBtn = document.getElementById('auth-submit-btn');
    
    if (mode === 'login') {
        tabLogin.classList.add('active');
        tabRegister.classList.remove('active');
        submitBtn.textContent = 'Sign In';
    } else {
        tabRegister.classList.add('active');
        tabLogin.classList.remove('active');
        submitBtn.textContent = 'Create Account';
    }
}

// ----------------------------------------------------
// API REQUEST INTERCEPTOR (Token Refresh Handler)
// ----------------------------------------------------
async function apiRequest(endpoint, options = {}) {
    if (!options.headers) {
        options.headers = {};
    }
    
    // Inject Access Token if present
    if (state.accessToken) {
        options.headers['Authorization'] = `Bearer ${state.accessToken}`;
    }
    
    let response = await fetch(`${API_BASE}${endpoint}`, options);
    
    // Token Expiry Mid-Action handling (401 response)
    if (response.status === 401 && endpoint !== '/auth/login' && endpoint !== '/auth/refresh') {
        const refreshed = await performTokenRefresh();
        if (refreshed) {
            // Retry request with new token
            options.headers['Authorization'] = `Bearer ${state.accessToken}`;
            response = await fetch(`${API_BASE}${endpoint}`, options);
        } else {
            // Session expired, force logout
            handleLogout();
            showToast('Session expired. Please sign in again.', 'error');
            throw new Error('Unauthorized');
        }
    }
    
    return response;
}

async function performTokenRefresh() {
    try {
        const response = await fetch(`${API_BASE}/auth/refresh`, { method: 'POST' });
        if (response.ok) {
            const data = await response.json();
            state.accessToken = data.access_token;
            return true;
        }
    } catch (e) {
        console.error("Token refresh failed", e);
    }
    return false;
}

async function silentTokenRefresh() {
    const success = await performTokenRefresh();
    if (success) {
        // Retrieve payload email (simple jwt decoder)
        try {
            const payload = JSON.parse(atob(state.accessToken.split('.')[1]));
            state.userEmail = payload.sub || 'Active User';
        } catch (e) {
            state.userEmail = 'Authenticated User';
        }
        showDashboard();
    }
}

// ----------------------------------------------------
// AUTHENTICATION LOGIC
// ----------------------------------------------------
async function handleAuthSubmit(event) {
    event.preventDefault();
    const email = document.getElementById('auth-email').value;
    const password = document.getElementById('auth-password').value;
    const submitBtn = document.getElementById('auth-submit-btn');
    
    submitBtn.disabled = true;
    submitBtn.textContent = 'Processing...';
    
    const endpoint = state.authMode === 'login' ? '/auth/login' : '/auth/register';
    
    try {
        const response = await fetch(`${API_BASE}${endpoint}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ email, password })
        });
        
        const data = await response.json();
        
        if (!response.ok) {
            showToast(data.detail || 'Authentication failed', 'error');
            return;
        }
        
        if (state.authMode === 'login') {
            state.accessToken = data.access_token;
            state.userEmail = email;
            showToast('Welcome back!', 'success');
            showDashboard();
        } else {
            showToast('Registration successful! Please log in.', 'success');
            switchAuthTab('login');
        }
    } catch (err) {
        showToast('Network error occurred.', 'error');
    } finally {
        submitBtn.disabled = false;
        submitBtn.textContent = state.authMode === 'login' ? 'Sign In' : 'Create Account';
    }
}

function handleLogout() {
    fetch(`${API_BASE}/auth/logout`, { method: 'POST' }).finally(() => {
        state.accessToken = null;
        state.userEmail = null;
        state.transactions = [];
        state.pagination = { limit: 20, offset: 0, total_records: 0 };
        
        document.getElementById('auth-section').classList.remove('hidden');
        document.getElementById('dashboard-section').classList.add('hidden');
        document.getElementById('auth-form').reset();
    });
}

function showDashboard() {
    document.getElementById('auth-section').classList.add('hidden');
    document.getElementById('dashboard-section').classList.remove('hidden');
    document.getElementById('user-display').textContent = state.userEmail;
    
    // Initial fetches
    fetchMetrics();
    fetchTransactions(true);
    fetchKeywordMappings();
}

// ----------------------------------------------------
// DATA FETCHING & RENDERING LOGIC
// ----------------------------------------------------
async function fetchMetrics() {
    try {
        const response = await apiRequest('/analytics/summary');
        if (response.ok) {
            state.metrics = await response.json();
            renderMetrics();
        }
    } catch (e) {
        console.error("Error fetching metrics", e);
    }
}

async function fetchTransactions(reset = false) {
    if (reset) {
        state.pagination.offset = 0;
        state.transactions = [];
    }
    
    try {
        const response = await apiRequest(`/transactions?limit=${state.pagination.limit}&offset=${state.pagination.offset}`);
        if (response.ok) {
            const data = await response.json();
            state.transactions = reset ? data.transactions : [...state.transactions, ...data.transactions];
            state.pagination = data.pagination;
            
            renderTransactions();
            
            // Toggle Load More button based on records count
            const loadMoreBtn = document.getElementById('load-more-btn');
            if (state.transactions.length < state.pagination.total_records) {
                loadMoreBtn.classList.remove('hidden');
            } else {
                loadMoreBtn.classList.add('hidden');
            }
        }
    } catch (e) {
        console.error("Error fetching transactions", e);
    }
}

function loadNextPage() {
    state.pagination.offset += state.pagination.limit;
    fetchTransactions(false);
}

// Cumulative Metric Reducer Render (Component A)
function renderMetrics() {
    const { total_credits, total_debits, projected_savings_pool, projected_points_pool, category_spending } = state.metrics;
    
    // Set text totals
    document.getElementById('total-credits-val').textContent = `₹${parseFloat(total_credits).toLocaleString('en-IN', { minimumFractionDigits: 2 })}`;
    document.getElementById('total-debits-val').textContent = `₹${parseFloat(total_debits).toLocaleString('en-IN', { minimumFractionDigits: 2 })}`;
    document.getElementById('savings-pool-val').textContent = `₹${parseFloat(projected_savings_pool).toLocaleString('en-IN', { minimumFractionDigits: 2 })}`;
    document.getElementById('points-pool-val').textContent = projected_points_pool.toLocaleString('en-IN');
    
    // Render progress bars
    const totalDebitsNum = parseFloat(total_debits);
    
    // Helper function to calculate and update bar percentage
    const updateBar = (idPrefix, amountKey) => {
        const amt = parseFloat(category_spending[amountKey]);
        const amountEl = document.getElementById(`${idPrefix}-amount`);
        const percentEl = document.getElementById(`${idPrefix}-percent`);
        const barEl = document.getElementById(`${idPrefix}-bar`);
        
        amountEl.textContent = `₹${amt.toLocaleString('en-IN', { minimumFractionDigits: 2 })}`;
        
        // Progress percentage calculation with division-by-zero checks (PRD 3.3.2)
        let percent = 0;
        if (totalDebitsNum > 0) {
            percent = Math.min(100, (amt / totalDebitsNum) * 100);
        }
        
        barEl.style.width = `${percent}%`;
        percentEl.textContent = `${percent.toFixed(0)}% of debits`;
    };
    
    updateBar('food', 'Food & Dining');
    updateBar('travel', 'Travel');
    updateBar('misc', 'Miscellaneous');
    
    // Special check for Salary category (pure credits, no debits ratio)
    const salaryAmt = Math.abs(parseFloat(category_spending['Salary']));
    document.getElementById('salary-amount').textContent = `₹${salaryAmt.toLocaleString('en-IN', { minimumFractionDigits: 2 })}`;
    // Salary bar width shows how much salary was spent/drawn or simply filled fully (100%) or credit flow proportion
    const creditsNum = parseFloat(total_credits);
    let salaryPercent = 0;
    if (creditsNum > 0) {
        salaryPercent = Math.min(100, (salaryAmt / creditsNum) * 100);
    }
    document.getElementById('salary-bar').style.width = `${salaryPercent}%`;
    document.getElementById('salary-percent').textContent = `${salaryPercent.toFixed(0)}% of credits`;
}

// Chronological Stream Render (Component B)
function renderTransactions() {
    const stream = document.getElementById('transaction-stream');
    
    if (state.transactions.length === 0) {
        stream.innerHTML = `
            <div class="empty-state">
                <p>No transactions ingested yet. Use the simulator above to get started!</p>
            </div>
        `;
        return;
    }
    
    stream.innerHTML = '';
    
    state.transactions.forEach(tx => {
        const isOutbound = tx.direction === 'OUTBOUND';
        const formattedAmount = isOutbound 
            ? `- ₹${Math.abs(parseFloat(tx.amount)).toLocaleString('en-IN', { minimumFractionDigits: 2 })}`
            : `+ ₹${parseFloat(tx.amount).toLocaleString('en-IN', { minimumFractionDigits: 2 })}`;
            
        const card = document.createElement('div');
        card.className = 'transaction-card';
        card.id = `tx-${tx.id}`;
        
        // Render expected savings/points sub-row dynamically
        const hasSavings = parseFloat(tx.expected_savings) > 0;
        const hasPoints = tx.expected_points > 0;
        let savingsRowHTML = '';
        if (hasSavings || hasPoints) {
            savingsRowHTML = `
                <div class="savings-subrow">
                    <span class="sparkle-icon">✨</span>
                    <span>Expected Savings: ₹${parseFloat(tx.expected_savings).toFixed(2)}</span>
                    ${hasPoints ? `<span class="points-text">+${tx.expected_points} points projected</span>` : ''}
                </div>
            `;
        }
        
        // Construct Card inner HTML
        card.innerHTML = `
            <div class="card-header-row">
                <div class="tx-time-block">
                    <div class="tx-dir-arrow ${isOutbound ? 'outbound' : 'inbound'}">
                        ${isOutbound ? '↓' : '↑'}
                    </div>
                    <span>${formatTimestamp(tx.transaction_timestamp)}</span>
                </div>
                <div class="amount-val ${isOutbound ? 'debit' : 'credit'}">
                    ${formattedAmount}
                </div>
            </div>
            
            <div class="card-body-row">
                <div class="tx-description" data-raw="Raw SMS: ${escapeHtml(tx.raw_message)}">
                    ${escapeHtml(tx.description)}
                </div>
                
                <!-- Category Select Dropdown (Component C) -->
                <div class="category-dropdown-container" id="dropdown-box-${tx.id}">
                    <select onchange="handleCategoryUpdate('${tx.id}', this)" id="select-${tx.id}">
                        <option value="Food & Dining" ${tx.category === 'Food & Dining' ? 'selected' : ''}>🍔 Food & Dining</option>
                        <option value="Travel" ${tx.category === 'Travel' ? 'selected' : ''}>🚗 Travel</option>
                        <option value="Salary" ${tx.category === 'Salary' ? 'selected' : ''}>💼 Salary</option>
                        <option value="Miscellaneous" ${tx.category === 'Miscellaneous' ? 'selected' : ''}>📦 Miscellaneous</option>
                    </select>
                    <div class="dropdown-spinner"></div>
                </div>
            </div>
            
            ${savingsRowHTML}
            
            <div class="tx-actions-footer">
                <button class="delete-tx-btn" onclick="handleDeleteTransaction('${tx.id}')">Delete Entry</button>
            </div>
        `;
        
        stream.appendChild(card);
    });
}

function formatTimestamp(isoStr) {
    const d = new Date(isoStr);
    return d.toLocaleString('en-IN', {
        day: '2-digit',
        month: 'short',
        year: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
        hour12: true
    });
}

// ----------------------------------------------------
// UI ACTIONS LOGIC
// ----------------------------------------------------

// 1. Ingest SMS Alert
async function handleIngest(event) {
    event.preventDefault();
    const rawInput = document.getElementById('raw-alert-input');
    const submitBtn = document.getElementById('ingest-submit-btn');
    const rawMessage = rawInput.value.strip ? rawInput.value.strip() : rawInput.value.trim();
    
    if (!rawMessage) return;
    
    submitBtn.disabled = true;
    submitBtn.textContent = 'Parsing Alert...';
    
    try {
        const response = await apiRequest('/transactions/ingest', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ raw_message: rawMessage })
        });
        
        const data = await response.json();
        
        if (response.status === 201) {
            showToast('Transaction parsed and saved!', 'success');
            // Prepend new transaction to feed
            state.transactions.unshift(data);
            renderTransactions();
            fetchMetrics();
            rawInput.value = '';
        } else if (response.status === 200) {
            // Idempotent duplicate match detected
            showToast('Alert already ingested. Duplicate skipped.', 'success');
        } else {
            showToast(data.detail || 'Could not parse transaction alert.', 'error');
        }
    } catch (e) {
        showToast('Ingestion failed due to connectivity issues.', 'error');
    } finally {
        submitBtn.disabled = false;
        submitBtn.textContent = 'Parse & Ingest Alert';
    }
}

// 2. Category Dropdown Update & Rolback (Component C)
async function handleCategoryUpdate(transactionId, selectElement) {
    const container = document.getElementById(`dropdown-box-${transactionId}`);
    
    // Store original value for revert rollback logic (PRD 4.2 Edge Case)
    const originalValue = state.transactions.find(t => t.id === transactionId).category;
    const newValue = selectElement.value;
    
    if (newValue === originalValue) return;
    
    // Set loading spinner state
    container.classList.add('loading');
    selectElement.disabled = true;
    
    try {
        const response = await apiRequest(`/transactions/${transactionId}/category`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ category: newValue })
        });
        
        if (response.ok) {
            const data = await response.json();
            showToast('Category updated!', 'success');
            
            // Sync state
            const txIndex = state.transactions.findIndex(t => t.id === transactionId);
            if (txIndex !== -1) {
                state.transactions[txIndex].category = data.transaction.category;
                state.transactions[txIndex].is_manual_override = true;
            }
            state.metrics = data.updated_metrics;
            
            // Re-render metrics visual bars
            renderMetrics();
        } else {
            // Revert state
            throw new Error('Update failed');
        }
    } catch (e) {
        // Rollback selector option
        selectElement.value = originalValue;
        showToast('Failed to update category. Please try again.', 'error');
    } finally {
        container.classList.remove('loading');
        selectElement.disabled = false;
    }
}

// 3. Delete entry
async function handleDeleteTransaction(transactionId) {
    if (!confirm('Are you sure you want to delete this transaction record?')) return;
    
    try {
        const response = await apiRequest(`/transactions/${transactionId}`, { method: 'DELETE' });
        if (response.ok) {
            const data = await response.json();
            showToast('Transaction deleted successfully.', 'success');
            
            // Sync and re-render
            state.transactions = state.transactions.filter(t => t.id !== transactionId);
            renderTransactions();
            state.metrics = data.updated_metrics;
            renderMetrics();
        } else {
            showToast('Deletion failed.', 'error');
        }
    } catch (e) {
        showToast('Failed to delete transaction.', 'error');
    }
}

// 4. Keywords Mappings CRUD
async function fetchKeywordMappings() {
    try {
        const response = await apiRequest('/keywords');
        if (response.ok) {
            const mappings = await response.json();
            renderKeywordMappings(mappings);
        }
    } catch (e) {
        console.error("Error fetching rules", e);
    }
}

function renderKeywordMappings(mappings) {
    const list = document.getElementById('rules-list-container');
    list.innerHTML = '';
    
    if (mappings.length === 0) {
        list.innerHTML = `<div class="card-subtitle" style="text-align:center; padding: 10px;">No custom mappings configured.</div>`;
        return;
    }
    
    mappings.forEach(m => {
        const item = document.createElement('div');
        item.className = 'rule-item';
        item.innerHTML = `
            <div class="rule-details">
                <span class="rule-kw">${escapeHtml(m.keyword)}</span>
                <span class="rule-cat">➡️ ${escapeHtml(m.assigned_category)}</span>
            </div>
            <button class="rule-delete-btn" onclick="handleDeleteRule('${m.id}')" title="Delete custom mapping">🗑️</button>
        `;
        list.appendChild(item);
    });
}

async function handleCreateRule(event) {
    event.preventDefault();
    const keywordInput = document.getElementById('rule-keyword-input');
    const catSelect = document.getElementById('rule-category-select');
    
    const keyword = keywordInput.value.trim();
    const category = catSelect.value;
    
    if (!keyword) return;
    
    try {
        const response = await apiRequest('/keywords', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ keyword, assigned_category: category })
        });
        
        if (response.status === 201) {
            showToast('Custom mapping added!', 'success');
            keywordInput.value = '';
            fetchKeywordMappings();
        } else {
            const data = await response.json();
            showToast(data.detail || 'Failed to create mapping.', 'error');
        }
    } catch (e) {
        showToast('Network error occurred.', 'error');
    }
}

async function handleDeleteRule(ruleId) {
    try {
        const response = await apiRequest(`/keywords/${ruleId}`, { method: 'DELETE' });
        if (response.ok) {
            showToast('Mapping deleted.', 'success');
            fetchKeywordMappings();
        }
    } catch (e) {
        showToast('Failed to delete mapping.', 'error');
    }
}

// ----------------------------------------------------
// UI PRESENTATION HELPERS
// ----------------------------------------------------
function showToast(message, type = 'success') {
    const container = document.getElementById('toast-container');
    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    toast.textContent = message;
    
    container.appendChild(toast);
    
    // Automatically fade out after 3 seconds
    setTimeout(() => {
        toast.style.opacity = '0';
        toast.style.transform = 'translate3d(100%, 0, 0)';
        setTimeout(() => toast.remove(), 300);
    }, 3000);
}

function escapeHtml(str) {
    if (!str) return '';
    return str.replace(/&/g, "&amp;")
              .replace(/</g, "&lt;")
              .replace(/>/g, "&gt;")
              .replace(/"/g, "&quot;")
              .replace(/'/g, "&#039;");
}
