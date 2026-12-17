let currentFilter = 'active';
let allVisitorsCache = [];
let currentPage = 1;
let pageSize = 10;
let currentFilteredList = [];

let activeFilters = {
    startDate: '',
    endDate: '',
    startTime: '',
    endTime: ''
};

// DOM Elements
const visitorForm = document.getElementById('visitorForm');
const timeHour = document.getElementById('timeHour');
const timeMinute = document.getElementById('timeMinute');
const timePeriod = document.getElementById('timePeriod');
const setCurrentTimeBtn = document.getElementById('setCurrentTimeBtn');
const messageBox = document.getElementById('message');
const submitBtn = document.getElementById('submitBtn');
const visitorsTableBody = document.getElementById('visitorsTableBody');
const emptyState = document.getElementById('emptyState');
const emptyStateText = document.getElementById('emptyStateText');
const activeBadge = document.getElementById('activeBadge');
const activeCount = document.getElementById('activeCount');
const tabActive = document.getElementById('tabActive');
const tabAll = document.getElementById('tabAll');
const totalCount = document.getElementById('totalCount');
const searchInput = document.getElementById('searchInput');

// Pagination Elements
const paginationContainer = document.getElementById('paginationContainer');
const paginationInfo = document.getElementById('paginationInfo');
const pageSizeSelect = document.getElementById('pageSizeSelect');
const prevPageBtn = document.getElementById('prevPageBtn');
const nextPageBtn = document.getElementById('nextPageBtn');
const pageIndicator = document.getElementById('pageIndicator');

// Filter Panel Elements
const toggleFilterBtn = document.getElementById('toggleFilterBtn');
const filterPanelBody = document.getElementById('filterPanelBody');
const filterStartDate = document.getElementById('filterStartDate');
const filterEndDate = document.getElementById('filterEndDate');
const filterStartTime = document.getElementById('filterStartTime');
const filterEndTime = document.getElementById('filterEndTime');
const applyFilterBtn = document.getElementById('applyFilterBtn');
const clearFilterBtn = document.getElementById('clearFilterBtn');
const exportFilteredLink = document.getElementById('exportFilteredLink');
const activeFilterBadge = document.getElementById('activeFilterBadge');
const filterSummaryText = document.getElementById('filterSummaryText');

function buildQueryString(filterType = currentFilter) {
    const params = new URLSearchParams();
    if (filterType) params.append('filter', filterType);
    if (activeFilters.startDate) params.append('start_date', activeFilters.startDate);
    if (activeFilters.endDate) params.append('end_date', activeFilters.endDate);
    if (activeFilters.startTime) params.append('start_time', activeFilters.startTime);
    if (activeFilters.endTime) params.append('end_time', activeFilters.endTime);
    return params.toString();
}

// Set current time in 12-hour format with AM/PM
function fillWithCurrentTime() {
    const now = new Date();
    let hours = now.getHours();
    const minutes = String(now.getMinutes()).padStart(2, '0');
    const period = hours >= 12 ? 'PM' : 'AM';
    hours = hours % 12 || 12;

    timeHour.value = String(hours).padStart(2, '0');
    timeMinute.value = minutes;
    timePeriod.value = period;
}

// Preset current time button handler
setCurrentTimeBtn.addEventListener('click', fillWithCurrentTime);

// Auto-advance and bounds checking for hour & minute inputs
timeHour.addEventListener('input', () => {
    let val = parseInt(timeHour.value, 10);
    if (!isNaN(val)) {
        if (val > 12) timeHour.value = '12';
        if (val < 1 && timeHour.value.length >= 2) timeHour.value = '01';
        if (timeHour.value.length >= 2 || val > 1) {
            timeMinute.focus();
            timeMinute.select();
        }
    }
});

timeMinute.addEventListener('input', () => {
    let val = parseInt(timeMinute.value, 10);
    if (!isNaN(val) && val > 59) {
        timeMinute.value = '59';
    }
});

// Show inline message notification
function showMessage(text, type = 'success') {
    messageBox.textContent = text;
    messageBox.className = `message-box ${type}`;
    messageBox.style.display = 'block';

    setTimeout(() => {
        messageBox.style.display = 'none';
    }, 4500);
}

// Fetch visitors from backend API
async function loadVisitors() {
    try {
        const queryString = buildQueryString();
        const response = await fetch(`/api/visitors?${queryString}`);
        const data = await response.json();

        if (data.status === 'success') {
            allVisitorsCache = data.visitors;
            renderVisitorsTable(filterVisitorsBySearch(allVisitorsCache));
            updateActiveCounts();

            // Update export link with active filter query
            if (exportFilteredLink) {
                exportFilteredLink.href = `/api/export?${buildQueryString('all')}`;
            }
        } else {
            console.error('Failed to load visitors:', data.message);
        }
    } catch (err) {
        console.error('Network error loading visitors:', err);
    }
}

// Update Active and Total Counts for badges & tabs
async function updateActiveCounts() {
    try {
        const [activeRes, allRes] = await Promise.all([
            fetch('/api/visitors?filter=active'),
            fetch('/api/visitors?filter=all')
        ]);
        const activeData = await activeRes.json();
        const allData = await allRes.json();

        if (activeData.status === 'success') {
            const count = activeData.visitors.length;
            activeBadge.innerHTML = `Currently Inside: <strong>${count}</strong>`;
            activeCount.textContent = count;
        }

        if (allData.status === 'success' && totalCount) {
            totalCount.textContent = allData.visitors.length;
        }
    } catch (err) {
        console.error('Count update error:', err);
    }
}

// Filter visitors based on search query
function filterVisitorsBySearch(visitors) {
    const query = searchInput.value.trim().toLowerCase();
    if (!query) return visitors;

    return visitors.filter(v =>
        (v.name && v.name.toLowerCase().includes(query)) ||
        (v.contact && v.contact.toLowerCase().includes(query)) ||
        (v.purpose && v.purpose.toLowerCase().includes(query))
    );
}

// Render the visitor rows in table with pagination
function renderVisitorsTable(visitors) {
    visitorsTableBody.innerHTML = '';
    currentFilteredList = visitors || [];

    const totalItems = currentFilteredList.length;

    if (totalItems === 0) {
        if (paginationContainer) paginationContainer.style.display = 'none';
        emptyState.style.display = 'block';
        emptyStateText.textContent = currentFilter === 'active'
            ? 'No visitors currently checked in.'
            : 'No visitor records found.';
        return;
    }

    emptyState.style.display = 'none';

    // Calculate pagination slices
    const totalPages = Math.ceil(totalItems / pageSize) || 1;
    if (currentPage > totalPages) currentPage = totalPages;
    if (currentPage < 1) currentPage = 1;

    const startIdx = (currentPage - 1) * pageSize;
    const endIdx = Math.min(startIdx + pageSize, totalItems);
    const pageItems = currentFilteredList.slice(startIdx, endIdx);

    pageItems.forEach(visitor => {
        const tr = document.createElement('tr');
        const isInside = visitor.status === 'IN';

        const actionCellHtml = isInside
            ? `<button type="button" class="btn btn-checkout btn-checkout-action" data-id="${visitor.id}" data-name="${escapeHtml(visitor.name)}">Check Out</button>`
            : `<span style="color: #64748b; font-size: 0.8rem;">Completed</span>`;

        tr.innerHTML = `
            <td><strong>${escapeHtml(visitor.name)}</strong></td>
            <td>${escapeHtml(visitor.contact)}</td>
            <td>${escapeHtml(visitor.purpose)}</td>
            <td>${escapeHtml(visitor.date || '')}</td>
            <td>${escapeHtml(formatTo12Hour(visitor.time_in))}</td>
            <td>${visitor.time_out ? escapeHtml(formatTo12Hour(visitor.time_out)) : '<span style="color:#94a3b8;">--</span>'}</td>
            <td>
                <span class="status-pill ${isInside ? 'in' : 'out'}">
                    ${isInside ? '● Inside' : 'Checked Out'}
                </span>
            </td>
            <td>${actionCellHtml}</td>
        `;
        visitorsTableBody.appendChild(tr);
    });

    // Update pagination controls
    if (paginationContainer) {
        paginationContainer.style.display = 'flex';
        paginationInfo.textContent = `Showing ${startIdx + 1}–${endIdx} of ${totalItems} records`;
        pageIndicator.textContent = `Page ${currentPage} of ${totalPages}`;
        prevPageBtn.disabled = currentPage <= 1;
        nextPageBtn.disabled = currentPage >= totalPages;
    }
}

function escapeHtml(str) {
    if (!str) return '';
    return String(str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#039;');
}

function formatTo12Hour(timeStr) {
    if (!timeStr) return '';
    timeStr = timeStr.trim();
    if (/AM|PM/i.test(timeStr)) return timeStr;
    const parts = timeStr.split(':');
    if (parts.length >= 2) {
        let hours = parseInt(parts[0], 10);
        const minutes = parts[1].substring(0, 2);
        const ampm = hours >= 12 ? 'PM' : 'AM';
        hours = hours % 12 || 12;
        const formattedHours = String(hours).padStart(2, '0');
        return `${formattedHours}:${minutes} ${ampm}`;
    }
    return timeStr;
}

function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute('content') : '';
}

// Check In Form Submit Handler
visitorForm.addEventListener('submit', async function (e) {
    e.preventDefault();
    submitBtn.disabled = true;
    submitBtn.textContent = 'Checking in...';

    let customTimeIn = undefined;
    const hasHour = timeHour.value.trim() !== '';
    const hasMinute = timeMinute.value.trim() !== '';

    if (hasHour && !hasMinute) {
        showMessage('Please enter the minute (00-59), or leave both blank for current time.', 'error');
        submitBtn.disabled = false;
        submitBtn.textContent = 'Check In Visitor';
        timeMinute.focus();
        return;
    }
    if (!hasHour && hasMinute) {
        showMessage('Please enter the hour (1-12), or leave both blank for current time.', 'error');
        submitBtn.disabled = false;
        submitBtn.textContent = 'Check In Visitor';
        timeHour.focus();
        return;
    }

    if (hasHour && hasMinute) {
        const hourVal = parseInt(timeHour.value, 10);
        const minVal = parseInt(timeMinute.value, 10);

        if (isNaN(hourVal) || hourVal < 1 || hourVal > 12) {
            showMessage('Hour must be between 1 and 12.', 'error');
            submitBtn.disabled = false;
            submitBtn.textContent = 'Check In Visitor';
            timeHour.focus();
            return;
        }
        if (isNaN(minVal) || minVal < 0 || minVal > 59) {
            showMessage('Minute must be between 0 and 59.', 'error');
            submitBtn.disabled = false;
            submitBtn.textContent = 'Check In Visitor';
            timeMinute.focus();
            return;
        }

        const formattedH = String(hourVal).padStart(2, '0');
        const formattedM = String(minVal).padStart(2, '0');
        customTimeIn = `${formattedH}:${formattedM} ${timePeriod.value}`;
    }

    const payload = {
        name: document.getElementById('name').value.trim(),
        contact: document.getElementById('contact').value.trim(),
        purpose: document.getElementById('purpose').value.trim(),
        timeIn: customTimeIn
    };

    try {
        const response = await fetch('/api/checkin', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRF-Token': getCsrfToken()
            },
            body: JSON.stringify(payload)
        });

        const result = await response.json();

        if (response.ok && result.status === 'success') {
            showMessage(result.message, 'success');
            visitorForm.reset();
            timeHour.value = '';
            timeMinute.value = '';
            loadVisitors();
        } else {
            showMessage(result.message || 'Error checking in visitor.', 'error');
        }
    } catch (err) {
        showMessage('Unable to connect to server.', 'error');
        console.error(err);
    } finally {
        submitBtn.disabled = false;
        submitBtn.textContent = 'Check In Visitor';
    }
});

// Event delegation for Check Out buttons
visitorsTableBody.addEventListener('click', function (e) {
    const btn = e.target.closest('.btn-checkout-action');
    if (btn) {
        const id = btn.getAttribute('data-id');
        const name = btn.getAttribute('data-name');
        handleCheckOut(id, name);
    }
});

// Check Out Click Handler
async function handleCheckOut(visitorId, visitorName) {
    if (!confirm(`Confirm check-out for ${visitorName}?`)) {
        return;
    }

    try {
        const response = await fetch(`/api/checkout/${visitorId}`, {
            method: 'POST',
            headers: {
                'X-CSRF-Token': getCsrfToken()
            }
        });

        const result = await response.json();

        if (response.ok && result.status === 'success') {
            showMessage(result.message, 'success');
            loadVisitors();
        } else {
            showMessage(result.message || 'Error checking out visitor.', 'error');
        }
    } catch (err) {
        showMessage('Unable to connect to server.', 'error');
        console.error(err);
    }
};

// Pagination Navigation Listeners
if (prevPageBtn) {
    prevPageBtn.addEventListener('click', () => {
        if (currentPage > 1) {
            currentPage--;
            renderVisitorsTable(currentFilteredList);
        }
    });
}

if (nextPageBtn) {
    nextPageBtn.addEventListener('click', () => {
        const totalPages = Math.ceil(currentFilteredList.length / pageSize) || 1;
        if (currentPage < totalPages) {
            currentPage++;
            renderVisitorsTable(currentFilteredList);
        }
    });
}

if (pageSizeSelect) {
    pageSizeSelect.addEventListener('change', () => {
        pageSize = parseInt(pageSizeSelect.value, 10) || 10;
        currentPage = 1;
        renderVisitorsTable(currentFilteredList);
    });
}

// Search Filter Listener
searchInput.addEventListener('input', () => {
    currentPage = 1;
    renderVisitorsTable(filterVisitorsBySearch(allVisitorsCache));
});

// Tab Switchers
tabActive.addEventListener('click', () => {
    currentFilter = 'active';
    currentPage = 1;
    tabActive.classList.add('active');
    tabAll.classList.remove('active');
    loadVisitors();
});

tabAll.addEventListener('click', () => {
    currentFilter = 'all';
    currentPage = 1;
    tabAll.classList.add('active');
    tabActive.classList.remove('active');
    loadVisitors();
});

// Initial Load on page open
loadVisitors();

// Authority Filter Handlers
toggleFilterBtn.addEventListener('click', () => {
    const isHidden = filterPanelBody.style.display === 'none';
    filterPanelBody.style.display = isHidden ? 'block' : 'none';
    toggleFilterBtn.textContent = isHidden ? 'Hide Filters' : 'Filter Range';
});

applyFilterBtn.addEventListener('click', () => {
    activeFilters.startDate = filterStartDate.value;
    activeFilters.endDate = filterEndDate.value;
    activeFilters.startTime = filterStartTime.value;
    activeFilters.endTime = filterEndTime.value;
    currentPage = 1;

    const hasAnyFilter = activeFilters.startDate || activeFilters.endDate || activeFilters.startTime || activeFilters.endTime;

    if (hasAnyFilter) {
        activeFilterBadge.style.display = 'inline-block';
        // Auto-switch to "All Records" tab so past dates are shown
        currentFilter = 'all';
        tabAll.classList.add('active');
        tabActive.classList.remove('active');

        let summaryParts = [];
        if (activeFilters.startDate && activeFilters.endDate) {
            summaryParts.push(`${activeFilters.startDate} to ${activeFilters.endDate}`);
        } else if (activeFilters.startDate) {
            summaryParts.push(`From ${activeFilters.startDate}`);
        } else if (activeFilters.endDate) {
            summaryParts.push(`Until ${activeFilters.endDate}`);
        }

        if (activeFilters.startTime || activeFilters.endTime) {
            summaryParts.push(`Time: ${activeFilters.startTime || '00:00'} - ${activeFilters.endTime || '23:59'}`);
        }

        filterSummaryText.textContent = `Filtered by: ${summaryParts.join(' | ')}`;
    } else {
        activeFilterBadge.style.display = 'none';
        filterSummaryText.textContent = '';
    }

    loadVisitors();
});

clearFilterBtn.addEventListener('click', () => {
    filterStartDate.value = '';
    filterEndDate.value = '';
    filterStartTime.value = '';
    filterEndTime.value = '';
    activeFilters = { startDate: '', endDate: '', startTime: '', endTime: '' };
    activeFilterBadge.style.display = 'none';
    filterSummaryText.textContent = '';
    currentPage = 1;
    loadVisitors();
});

// Change Password Modal Logic
const pwdModal = document.getElementById('pwdModal');
const openPwdModalBtn = document.getElementById('openPwdModalBtn');
const closePwdModalBtn = document.getElementById('closePwdModalBtn');
const cancelPwdModalBtn = document.getElementById('cancelPwdModalBtn');
const changePwdForm = document.getElementById('changePwdForm');
const pwdMessage = document.getElementById('pwdMessage');
const savePwdBtn = document.getElementById('savePwdBtn');

function closePwdModal() {
    if (!pwdModal) return;
    pwdModal.style.display = 'none';
    changePwdForm.reset();
    pwdMessage.style.display = 'none';
}

if (openPwdModalBtn && pwdModal) {
    openPwdModalBtn.addEventListener('click', () => {
        pwdModal.style.display = 'flex';
        document.getElementById('currentPassword').focus();
    });
    closePwdModalBtn.addEventListener('click', closePwdModal);
    cancelPwdModalBtn.addEventListener('click', closePwdModal);
    pwdModal.addEventListener('click', (e) => {
        if (e.target === pwdModal) closePwdModal();
    });

    changePwdForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        savePwdBtn.disabled = true;
        savePwdBtn.textContent = 'Updating...';

        const payload = {
            currentPassword: document.getElementById('currentPassword').value,
            newPassword: document.getElementById('newPassword').value,
            confirmPassword: document.getElementById('confirmNewPassword').value
        };

        try {
            const response = await fetch('/api/change-password', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'X-CSRF-Token': getCsrfToken()
                },
                body: JSON.stringify(payload)
            });
            const result = await response.json();
            pwdMessage.textContent = result.message;
            pwdMessage.className = `message-box ${response.ok && result.status === 'success' ? 'success' : 'error'}`;
            pwdMessage.style.display = 'block';

            if (response.ok && result.status === 'success') {
                setTimeout(closePwdModal, 1200);
            }
        } catch (err) {
            pwdMessage.textContent = 'Unable to connect to server.';
            pwdMessage.className = 'message-box error';
            pwdMessage.style.display = 'block';
        } finally {
            savePwdBtn.disabled = false;
            savePwdBtn.textContent = 'Update Password';
        }
    });
}

// Periodic auto-refresh every 30 seconds for live accuracy
setInterval(loadVisitors, 30000);
