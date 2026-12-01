/* ========================================================
   LIBASPOS — INTERACTIVE FRONTEND ENGINE
   - Toast Notifications & Custom Confirmation Dialog
   - Mobile Drawer Navigation & Modal Keyboard Controls
   - POS Cart, Live Search & ACID Checkout
   - Chart.js Analytics Visualizations
   - Live MongoDB explain() Benchmark Explorer
======================================================== */

let posCart = [];
let debounceTimer = null;
let customerDebounceTimer = null;
let currentCategoryId = "";
let pendingConfirmForm = null;

// ========================================================
// 0. UI UTILITIES (TOASTS, CONFIRMATION, SIDEBAR, MODALS)
// ========================================================

function showToast(message, type = "success") {
    const container = document.getElementById("toastContainer");
    if (!container) return;

    const toast = document.createElement("div");
    toast.className = `toast toast-${type}`;

    const textSpan = document.createElement("span");
    textSpan.textContent = message;

    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "alert-close";
    closeBtn.textContent = "×";
    closeBtn.onclick = () => toast.remove();

    toast.appendChild(textSpan);
    toast.appendChild(closeBtn);
    container.appendChild(toast);

    setTimeout(() => {
        if (toast.parentElement) toast.remove();
    }, 4500);
}

function confirmFormSubmit(event, title, message) {
    event.preventDefault();
    pendingConfirmForm = event.target;
    const modal = document.getElementById("confirmModal");
    if (!modal) return true;

    document.getElementById("confirmModalTitle").textContent = title || "Confirm Action";
    document.getElementById("confirmModalMessage").textContent = message || "Are you sure you want to proceed?";
    modal.style.display = "flex";
    return false;
}

function resolveConfirmModal(confirmed) {
    const modal = document.getElementById("confirmModal");
    if (modal) modal.style.display = "none";

    if (confirmed && pendingConfirmForm) {
        const form = pendingConfirmForm;
        pendingConfirmForm = null;
        form.submit();
    } else {
        pendingConfirmForm = null;
    }
}

function toggleMobileSidebar(forceOpen) {
    const sidebar = document.getElementById("appSidebar");
    const backdrop = document.getElementById("sidebarBackdrop");
    if (!sidebar || !backdrop) return;

    const shouldOpen = typeof forceOpen === "boolean" ? forceOpen : !sidebar.classList.contains("open");
    sidebar.classList.toggle("open", shouldOpen);
    backdrop.classList.toggle("open", shouldOpen);
}

function closeAllModals() {
    document.querySelectorAll(".modal-backdrop").forEach(m => {
        m.style.display = "none";
    });
    pendingConfirmForm = null;
}

document.addEventListener("keydown", e => {
    if (e.key === "Escape") {
        closeAllModals();
        toggleMobileSidebar(false);
    }
});

document.addEventListener("click", e => {
    if (e.target && e.target.classList && e.target.classList.contains("modal-backdrop")) {
        e.target.style.display = "none";
        if (e.target.id === "confirmModal") pendingConfirmForm = null;
    }
});

function formatPKR(val) {
    return "Rs. " + Number(val || 0).toLocaleString("en-PK", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2
    });
}

function formatAxisPKR(val) {
    const num = Number(val || 0);
    if (num >= 1000000) return "Rs. " + (num / 1000000).toFixed(1) + "M";
    if (num >= 1000) return "Rs. " + (num / 1000).toFixed(0) + "k";
    return "Rs. " + num.toFixed(0);
}

function escapeAttr(str) {
    return String(str ?? "")
        .replace(/&/g, "&amp;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;");
}

// ========================================================
// 1. POINT OF SALE (POS) CART ENGINE
// ========================================================

function addToPosCartFromEl(el) {
    if (!el) return;
    addToPosCart(
        el.dataset.id,
        el.dataset.name,
        el.dataset.sku,
        Number(el.dataset.price),
        Number(el.dataset.tax),
        Number(el.dataset.stock)
    );
}

function addToPosCart(id, name, sku, price, taxRate, stock) {
    if (stock <= 0) {
        showToast("This item is currently out of stock.", "warning");
        return;
    }

    const existingIndex = posCart.findIndex(item => item.product_id === id);

    if (existingIndex > -1) {
        if (posCart[existingIndex].quantity + 1 > stock) {
            showToast(`Only ${stock} units available in inventory for "${name}".`, "warning");
            return;
        }
        posCart[existingIndex].quantity += 1;
    } else {
        posCart.push({
            product_id: id,
            name: name,
            sku: sku,
            price: Number(price),
            tax_rate: Number(taxRate),
            stock: Number(stock),
            quantity: 1
        });
    }

    renderPosCart();
    showToast(`Added "${name}" to register.`, "success");
}

function updateCartQuantity(index, delta) {
    if (!posCart[index]) return;

    const newQty = posCart[index].quantity + delta;
    if (newQty <= 0) {
        posCart.splice(index, 1);
    } else if (newQty > posCart[index].stock) {
        showToast(`Maximum available stock is ${posCart[index].stock} units.`, "warning");
        return;
    } else {
        posCart[index].quantity = newQty;
    }

    renderPosCart();
}

function removeCartItem(index) {
    posCart.splice(index, 1);
    renderPosCart();
}

function clearCart() {
    posCart = [];
    renderPosCart();
}

function renderPosCart() {
    const container = document.getElementById("posCartContainer");
    const subtotalEl = document.getElementById("posSubtotal");
    const taxEl = document.getElementById("posTaxAmount");
    const grandTotalEl = document.getElementById("posGrandTotal");
    const btnCheckout = document.getElementById("btnCheckout");
    const cartCountBadge = document.getElementById("cartItemsCountBadge");

    if (!container) return;

    const totalUnits = posCart.reduce((sum, item) => sum + item.quantity, 0);
    if (cartCountBadge) cartCountBadge.textContent = `${totalUnits} item${totalUnits === 1 ? "" : "s"}`;

    if (posCart.length === 0) {
        container.innerHTML = `
            <div class="cart-empty-state">
                <div style="font-size:32px; margin-bottom:6px;">🛒</div>
                <p style="font-weight:600; color:var(--text-secondary);">Cart is empty</p>
                <small style="color:var(--muted)">Select any clothing item from the catalog to start a sale.</small>
            </div>
        `;
        if (subtotalEl) subtotalEl.textContent = "Rs. 0.00";
        if (taxEl) taxEl.textContent = "Rs. 0.00";
        if (grandTotalEl) grandTotalEl.textContent = "Rs. 0.00";
        const discountRow = document.getElementById("posDiscountRow");
        if (discountRow) discountRow.style.display = "none";
        if (btnCheckout) btnCheckout.disabled = true;
        return;
    }

    const discountEl = document.getElementById("posDiscountPercent");
    const discountPct = discountEl ? Math.max(0, Math.min(100, Number(discountEl.value) || 0)) : 0;
    const discountFactor = 1 - discountPct / 100;

    let subtotal = 0;
    let totalDiscount = 0;
    let finalTax = 0;
    let itemsHtml = "";

    posCart.forEach((item, index) => {
        const lineGross = item.price * item.quantity;
        const lineDiscounted = lineGross * discountFactor;
        const lineDiscount = lineGross - lineDiscounted;
        const lineTax = (lineDiscounted * item.tax_rate) / 100;
        const lineTotal = lineDiscounted + lineTax;

        subtotal += lineGross;
        totalDiscount += lineDiscount;
        finalTax += lineTax;

        itemsHtml += `
            <div class="cart-item-row">
                <div class="cart-item-info">
                    <strong class="cart-item-title">${escapeAttr(item.name)}</strong>
                    <div class="cart-item-meta">
                        <span>${formatPKR(item.price)}</span> &bull;
                        <span class="badge badge-purple" style="padding:1px 6px; font-size:10px;">${item.tax_rate}% GST</span>
                    </div>
                </div>

                <div class="cart-qty-controls">
                    <button type="button" class="qty-btn" aria-label="Decrease quantity" onclick="updateCartQuantity(${index}, -1)">-</button>
                    <span class="qty-num">${item.quantity}</span>
                    <button type="button" class="qty-btn" aria-label="Increase quantity" onclick="updateCartQuantity(${index}, 1)">+</button>
                </div>

                <div class="cart-line-total">
                    <strong>${formatPKR(lineTotal)}</strong>
                    <button type="button" class="remove-btn" title="Remove item" onclick="removeCartItem(${index})">×</button>
                </div>
            </div>
        `;
    });

    container.innerHTML = itemsHtml;

    const taxableAfterDiscount = Math.max(0, subtotal - totalDiscount);
    const grandTotal = Math.max(0, taxableAfterDiscount + finalTax);

    const discountRow = document.getElementById("posDiscountRow");
    const discountAmountEl = document.getElementById("posDiscountAmount");
    if (discountRow && discountAmountEl) {
        if (discountPct > 0) {
            discountRow.style.display = "flex";
            discountAmountEl.textContent = "-" + formatPKR(totalDiscount);
        } else {
            discountRow.style.display = "none";
        }
    }

    if (subtotalEl) subtotalEl.textContent = formatPKR(subtotal);
    if (taxEl) taxEl.textContent = formatPKR(finalTax);
    if (grandTotalEl) grandTotalEl.textContent = formatPKR(grandTotal);
    if (btnCheckout) btnCheckout.disabled = false;
}

// ========================================================
// 2. LIVE POS CHECKOUT (ACID TRANSACTION VIA FETCH)
// ========================================================

async function submitCheckout() {
    if (posCart.length === 0) {
        showToast("Please add items to the cart before checkout.", "warning");
        return;
    }

    const customerSelect = document.getElementById("posCustomerSelect");
    const customerId = customerSelect ? customerSelect.value : null;

    const paymentMethodEl = document.querySelector('input[name="paymentMethod"]:checked');
    const paymentMethod = paymentMethodEl ? paymentMethodEl.value : "cash";

    const discountEl = document.getElementById("posDiscountPercent");
    const discountPct = discountEl ? Math.max(0, Math.min(100, Number(discountEl.value) || 0)) : 0;

    const btnCheckout = document.getElementById("btnCheckout");
    if (btnCheckout) {
        btnCheckout.disabled = true;
        btnCheckout.textContent = "Processing Transaction...";
    }

    try {
        const response = await fetch("/pos/checkout", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                cart: posCart,
                customer_id: customerId,
                payment_method: paymentMethod,
                discount_percent: discountPct
            })
        });

        const result = await response.json();

        if (response.ok && result.success) {
            clearCart();
            if (discountEl) discountEl.value = 0;
            showToast(`Sale ${result.receipt.invoice_no} completed!`, "success");
            showReceiptModal(result.receipt);

            // Refresh product catalog stock counts live
            const searchInput = document.getElementById("posSearchInput");
            fetchPosProducts(searchInput ? searchInput.value.trim() : "", currentCategoryId);
        } else {
            showToast(result.error || "Transaction could not be completed.", "error");
        }
    } catch (err) {
        showToast("Network or server error: " + err.message, "error");
    } finally {
        if (btnCheckout) {
            btnCheckout.disabled = posCart.length === 0;
            btnCheckout.textContent = "Complete Sale (Atomic Transaction)";
        }
    }
}

// ========================================================
// 3. POS CATALOG SEARCH, CATEGORY & CUSTOMER SEARCH
// ========================================================

function filterCategory(catId, btnEl) {
    currentCategoryId = catId;
    document.querySelectorAll(".cat-pill").forEach(p => p.classList.remove("active"));
    if (btnEl) btnEl.classList.add("active");

    const searchInput = document.getElementById("posSearchInput");
    const query = searchInput ? searchInput.value.trim() : "";
    fetchPosProducts(query, currentCategoryId);
}

const posSearchInput = document.getElementById("posSearchInput");
if (posSearchInput) {
    posSearchInput.addEventListener("input", function() {
        clearTimeout(debounceTimer);
        const query = this.value.trim();
        debounceTimer = setTimeout(() => {
            fetchPosProducts(query, currentCategoryId);
        }, 240);
    });
}

const posCustomerSearchInput = document.getElementById("posCustomerSearch");
if (posCustomerSearchInput) {
    posCustomerSearchInput.addEventListener("input", function() {
        clearTimeout(customerDebounceTimer);
        const q = this.value.trim();
        customerDebounceTimer = setTimeout(async () => {
            try {
                const res = await fetch(`/api/customers/search?q=${encodeURIComponent(q)}`);
                const list = await res.json();
                const sel = document.getElementById("posCustomerSelect");
                if (!sel) return;
                const prev = sel.value;
                sel.innerHTML = `<option value="">Walk-in Guest</option>` +
                    list.map(c => `<option value="${escapeAttr(c.id)}">${escapeAttr(c.name)} (${escapeAttr(c.phone)})</option>`).join("");
                if (prev && list.some(c => c.id === prev)) {
                    sel.value = prev;
                } else if (list.length > 0 && q.length > 0) {
                    sel.value = list[0].id;
                }
            } catch (err) {
                console.error("Customer search failed:", err);
            }
        }, 250);
    });
}

async function fetchPosProducts(query, categoryId) {
    const grid = document.getElementById("posProductGrid");
    if (!grid) return;

    try {
        const url = `/api/products/search?q=${encodeURIComponent(query)}&category=${encodeURIComponent(categoryId)}`;
        const res = await fetch(url);
        const items = await res.json();

        if (!items || items.length === 0) {
            grid.innerHTML = `
                <div style="grid-column: 1/-1; text-align:center; padding:40px; color:var(--muted)">
                    No clothing items match your search criteria.
                </div>
            `;
            return;
        }

        grid.innerHTML = items.map(prod => `
            <button type="button"
                    class="pos-product-card ${prod.stock <= 0 ? "out-of-stock" : ""}"
                    data-id="${escapeAttr(prod.id)}"
                    data-name="${escapeAttr(prod.name)}"
                    data-sku="${escapeAttr(prod.sku)}"
                    data-price="${prod.price}"
                    data-tax="${prod.tax_rate}"
                    data-stock="${prod.stock}"
                    onclick="addToPosCartFromEl(this)">
                <div class="prod-card-top">
                    <span class="badge badge-secondary" style="font-size:10px;">${escapeAttr(prod.category || prod.sku)}</span>
                    ${prod.stock <= 0
                        ? '<span class="badge badge-danger">Out of Stock</span>'
                        : (prod.stock <= 10
                            ? `<span class="badge badge-warning">${prod.stock} left</span>`
                            : `<span class="badge badge-success">${prod.stock} in stock</span>`)}
                </div>

                <div class="prod-card-info">
                    <strong class="prod-name">${escapeAttr(prod.name)}</strong>
                    <small class="prod-sku">${escapeAttr(prod.sku)}</small>
                </div>

                <div class="prod-card-bottom">
                    <div class="prod-price">${formatPKR(prod.price)}</div>
                    <span class="prod-tax-tag">+${prod.tax_rate}% GST</span>
                </div>
            </button>
        `).join("");
    } catch (e) {
        console.error("Product search failed:", e);
    }
}

// ========================================================
// 4. UNIVERSAL RECEIPT MODAL
// ========================================================

function _populateReceiptModal(data) {
    document.getElementById("recInvoiceNo").textContent = data.invoice_no || "N/A";
    document.getElementById("recDate").textContent = data.date || "Just now";
    document.getElementById("recCustomer").textContent = data.customer_name || "Walk-in Guest";
    document.getElementById("recPayment").textContent = data.payment_method || "Cash";

    const tbody = document.getElementById("recItemsBody");
    const items = data.items || [];
    tbody.innerHTML = items.map(it => {
        const lineTotal = it.line_total !== undefined
            ? it.line_total
            : (Number(it.subtotal || 0) + Number(it.tax_amount || 0));
        return `
            <tr>
                <td>${escapeAttr(it.name || it.product_name || "Item")}</td>
                <td style="text-align:center">${it.quantity}</td>
                <td style="text-align:right">${formatPKR(it.price)}</td>
                <td style="text-align:right">${it.tax_rate}%</td>
                <td style="text-align:right">${formatPKR(lineTotal)}</td>
            </tr>
        `;
    }).join("");

    document.getElementById("recSubtotal").textContent = formatPKR(data.subtotal || 0);

    const discRow = document.getElementById("recDiscountRow");
    const discEl = document.getElementById("recDiscount");
    const discAmt = Number(data.discount_amount || 0);
    if (discRow && discEl) {
        if (discAmt > 0) {
            discRow.style.display = "flex";
            discEl.textContent = "-" + formatPKR(discAmt);
        } else {
            discRow.style.display = "none";
        }
    }

    document.getElementById("recTax").textContent = formatPKR(data.tax_amount || 0);
    document.getElementById("recGrandTotal").textContent = formatPKR(data.grand_total || 0);

    const txBadge = document.getElementById("recTxBadge");
    if (txBadge && data.transaction_mode) {
        txBadge.textContent = data.transaction_mode;
    }

    document.getElementById("receiptModal").style.display = "flex";
}

function showReceiptModal(receipt) {
    _populateReceiptModal(receipt);
}

async function loadReceipt(invoiceId) {
    try {
        const res = await fetch(`/invoices/${invoiceId}/receipt`);
        const data = await res.json();
        if (res.ok) {
            _populateReceiptModal(data);
        } else {
            showToast(data.error || "Error loading invoice receipt.", "error");
        }
    } catch (e) {
        showToast("Failed to load invoice receipt: " + e.message, "error");
    }
}

function closeReceiptModal() {
    const modal = document.getElementById("receiptModal");
    if (modal) modal.style.display = "none";
}

document.querySelectorAll(".pay-method-pill input").forEach(radio => {
    radio.addEventListener("change", function() {
        document.querySelectorAll(".pay-method-pill").forEach(p => p.classList.remove("active"));
        this.closest(".pay-method-pill").classList.add("active");
    });
});

// ========================================================
// 5. CHART.JS VISUALIZATIONS
// ========================================================

function initDashboardChart(monthlyTrends) {
    const canvas = document.getElementById("dashboardRevenueChart");
    if (!canvas || typeof Chart === "undefined") return;

    new Chart(canvas, {
        type: "line",
        data: {
            labels: monthlyTrends.map(t => t.period),
            datasets: [
                {
                    label: "Gross Revenue (PKR)",
                    data: monthlyTrends.map(t => t.gross_revenue),
                    borderColor: "#059669",
                    backgroundColor: "rgba(16, 185, 129, 0.14)",
                    fill: true,
                    tension: 0.35,
                    borderWidth: 2.5,
                    pointRadius: 3.5,
                    pointBackgroundColor: "#059669"
                },
                {
                    label: "Sales Tax Collected (PKR)",
                    data: monthlyTrends.map(t => t.tax_collected),
                    borderColor: "#f59e0b",
                    backgroundColor: "rgba(245, 158, 11, 0.1)",
                    fill: false,
                    tension: 0.35,
                    borderWidth: 2,
                    borderDash: [5, 5],
                    pointRadius: 3,
                    pointBackgroundColor: "#f59e0b"
                }
            ]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: { legend: { position: "top" } },
            scales: {
                y: {
                    beginAtZero: true,
                    ticks: { callback: formatAxisPKR }
                }
            }
        }
    });
}

function initDashboardCategoryChart(categoryRevenue) {
    const canvas = document.getElementById("dashboardCategoryChart");
    if (!canvas || typeof Chart === "undefined" || !categoryRevenue || categoryRevenue.length === 0) return;

    new Chart(canvas, {
        type: "doughnut",
        data: {
            labels: categoryRevenue.map(c => c.category_name),
            datasets: [{
                data: categoryRevenue.map(c => c.total_revenue),
                backgroundColor: ["#059669", "#10b981", "#2563eb", "#f59e0b", "#7c3aed", "#06b6d4"],
                borderWidth: 2,
                borderColor: "#ffffff"
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { position: "bottom", labels: { boxWidth: 12, font: { size: 11 } } }
            }
        }
    });
}

function initReportsCharts(monthlyTrends, topProducts, taxBreakdown, categoryRevenue) {
    const monthlyCanvas = document.getElementById("monthlyTaxChart");
    if (monthlyCanvas && typeof Chart !== "undefined" && monthlyTrends.length > 0) {
        new Chart(monthlyCanvas, {
            type: "bar",
            data: {
                labels: monthlyTrends.map(t => t.period),
                datasets: [
                    {
                        label: "Taxable Sales (PKR)",
                        data: monthlyTrends.map(t => t.taxable_sales),
                        backgroundColor: "rgba(5, 150, 105, 0.8)",
                        borderRadius: 5
                    },
                    {
                        label: "Sales Tax Collected (PKR)",
                        data: monthlyTrends.map(t => t.tax_collected),
                        backgroundColor: "rgba(245, 158, 11, 0.85)",
                        borderRadius: 5
                    }
                ]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { position: "top" } },
                scales: {
                    x: { stacked: true },
                    y: { stacked: true, ticks: { callback: formatAxisPKR } }
                }
            }
        });
    }

    const bracketCanvas = document.getElementById("taxBracketChart");
    if (bracketCanvas && typeof Chart !== "undefined" && taxBreakdown.length > 0) {
        new Chart(bracketCanvas, {
            type: "doughnut",
            data: {
                labels: taxBreakdown.map(b => b.bracket_name),
                datasets: [{
                    data: taxBreakdown.map(b => b.tax_collected),
                    backgroundColor: ["#64748b", "#10b981", "#2563eb", "#7c3aed", "#f59e0b"],
                    borderWidth: 2,
                    borderColor: "#ffffff"
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { position: "bottom" } }
            }
        });
    }

    const topProdCanvas = document.getElementById("topProductsChart");
    if (topProdCanvas && typeof Chart !== "undefined" && topProducts.length > 0) {
        new Chart(topProdCanvas, {
            type: "bar",
            data: {
                labels: topProducts.map(p => p.name.length > 20 ? p.name.substring(0, 20) + "..." : p.name),
                datasets: [{
                    label: "Revenue Generated (PKR)",
                    data: topProducts.map(p => p.revenue),
                    backgroundColor: "#2563eb",
                    borderRadius: 5
                }]
            },
            options: {
                indexAxis: "y",
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { display: false } },
                scales: {
                    x: { ticks: { callback: formatAxisPKR } }
                }
            }
        });
    }

    const categoryCanvas = document.getElementById("categoryRevenueChart");
    if (categoryCanvas && typeof Chart !== "undefined" && categoryRevenue && categoryRevenue.length > 0) {
        new Chart(categoryCanvas, {
            type: "bar",
            data: {
                labels: categoryRevenue.map(c => c.category_name.length > 18 ? c.category_name.substring(0, 18) + "..." : c.category_name),
                datasets: [{
                    label: "Category Revenue (PKR)",
                    data: categoryRevenue.map(c => c.total_revenue),
                    backgroundColor: "#10b981",
                    borderRadius: 5
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { display: false } },
                scales: {
                    y: { ticks: { callback: formatAxisPKR } }
                }
            }
        });
    }
}

// ========================================================
// 6. QUICK CUSTOMER REGISTRATION FROM POS
// ========================================================

function openPosQuickCustomerModal() {
    const modal = document.getElementById("posQuickCustomerModal");
    if (modal) modal.style.display = "flex";
}

function closePosQuickCustomerModal() {
    const modal = document.getElementById("posQuickCustomerModal");
    if (modal) modal.style.display = "none";
}

async function submitPosQuickCustomer(e) {
    e.preventDefault();
    const name = document.getElementById("quickCustName").value.trim();
    const phone = document.getElementById("quickCustPhone").value.trim();
    const email = document.getElementById("quickCustEmail").value.trim();
    const address = document.getElementById("quickCustAddress").value.trim();
    const btn = document.getElementById("btnSaveQuickCust");

    if (!name || !phone) {
        showToast("Please enter customer name and phone number.", "warning");
        return;
    }

    if (btn) {
        btn.disabled = true;
        btn.textContent = "Registering...";
    }

    try {
        const res = await fetch("/pos/customer/quick-add", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ name, phone, email, address })
        });
        const data = await res.json();

        if (res.ok && data.success) {
            const select = document.getElementById("posCustomerSelect");
            if (select) {
                const opt = document.createElement("option");
                opt.value = data.customer.id;
                opt.textContent = `${data.customer.name} (${data.customer.phone})`;
                opt.selected = true;
                select.appendChild(opt);
            }
            closePosQuickCustomerModal();
            document.getElementById("posQuickCustomerForm").reset();
            showToast(`Customer "${data.customer.name}" added and selected.`, "success");
        } else {
            showToast(data.error || "Could not register customer.", "error");
        }
    } catch (err) {
        showToast("Network error: " + err.message, "error");
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.textContent = "Save & Select";
        }
    }
}

// ========================================================
// 7. PRODUCT DETAILS & CUSTOMER HISTORY MODALS
// ========================================================

async function viewProductDetails(productId) {
    try {
        const res = await fetch(`/api/products/${productId}`);
        const data = await res.json();
        if (res.ok) {
            document.getElementById("prodModalTitle").textContent = data.name;
            document.getElementById("prodModalSku").textContent = "SKU: " + data.sku;
            document.getElementById("prodModalCategory").textContent = data.category_name;
            document.getElementById("prodModalTaxRate").textContent = data.tax_rate + "% GST";
            document.getElementById("prodModalPrice").textContent = formatPKR(data.price);
            document.getElementById("prodModalCostPrice").textContent = formatPKR(data.cost_price);
            document.getElementById("prodModalStock").textContent = data.quantity + " units";
            document.getElementById("prodModalReorder").textContent = data.reorder_level + " units";
            document.getElementById("prodModalSoldQty").textContent = data.total_sold + " units";
            document.getElementById("prodModalSoldRev").textContent = formatPKR(data.total_revenue);
            document.getElementById("prodModalDescription").textContent = data.description || "No description available.";
            document.getElementById("productDetailModal").style.display = "flex";
        } else {
            showToast(data.error || "Product not found.", "error");
        }
    } catch (e) {
        showToast("Failed to load product details: " + e.message, "error");
    }
}

function closeProductDetailModal() {
    const modal = document.getElementById("productDetailModal");
    if (modal) modal.style.display = "none";
}

async function loadCustomerHistory(customerId) {
    const modal = document.getElementById("customerHistoryModal");
    const body = document.getElementById("custHistBody");
    if (!modal || !body) return;

    modal.style.display = "flex";
    body.innerHTML = `<p style="text-align:center; padding:30px; color:var(--muted)">Loading customer purchase records...</p>`;

    try {
        const res = await fetch(`/api/customers/${customerId}/history`);
        const data = await res.json();
        if (res.ok) {
            document.getElementById("custHistName").textContent = data.customer_name + " — Purchase History";
            document.getElementById("custHistContact").textContent = `Phone: ${data.phone} | Email: ${data.email} | Recent Invoices: ${data.total_invoices}`;

            if (!data.invoices || data.invoices.length === 0) {
                body.innerHTML = `<div style="text-align:center; padding:30px; color:var(--muted)">No previous purchases recorded for this customer.</div>`;
                return;
            }

            body.innerHTML = `
                <table class="data-table" style="font-size:12.5px;">
                    <thead>
                        <tr>
                            <th>Invoice #</th>
                            <th>Date</th>
                            <th>Items</th>
                            <th>Tax</th>
                            <th>Total</th>
                            <th>Receipt</th>
                        </tr>
                    </thead>
                    <tbody>
                        ${data.invoices.map(inv => `
                            <tr>
                                <td><strong>${escapeAttr(inv.invoice_no)}</strong></td>
                                <td><small style="color:var(--text-secondary)">${escapeAttr(inv.date)}</small></td>
                                <td><span class="badge badge-secondary">${inv.items_count} items</span></td>
                                <td>${formatPKR(inv.tax)}</td>
                                <td><strong style="color:var(--primary-dark)">${formatPKR(inv.total)}</strong></td>
                                <td>
                                    <button type="button" class="btn btn-sm btn-secondary" onclick="loadReceipt('${escapeAttr(inv.id)}')">
                                        Receipt
                                    </button>
                                </td>
                            </tr>
                        `).join("")}
                    </tbody>
                </table>
            `;
        } else {
            body.innerHTML = `<div style="color:var(--danger); padding:20px;">Failed to load history: ${escapeAttr(data.error)}</div>`;
        }
    } catch (e) {
        body.innerHTML = `<div style="color:var(--danger); padding:20px;">Error: ${escapeAttr(e.message)}</div>`;
    }
}

function closeCustomerHistoryModal() {
    const modal = document.getElementById("customerHistoryModal");
    if (modal) modal.style.display = "none";
}

// ========================================================
// 8. LIVE MONGODB EXPLAIN() BENCHMARK RUNNER
// ========================================================

async function runLiveExplainBenchmark() {
    const btn = document.getElementById("btnRunExplain");
    const container = document.getElementById("explainResultsContainer");
    if (!container) return;

    if (btn) {
        btn.disabled = true;
        btn.textContent = "Running explain('executionStats')...";
    }
    container.innerHTML = `<div style="text-align:center; padding:32px; color:var(--muted);">Executing live MongoDB query planner benchmarks...</div>`;

    try {
        const res = await fetch("/api/mongodb-lab/explain");
        const data = await res.json();
        if (!res.ok || !data.success) {
            throw new Error(data.error || "Benchmark failed");
        }

        container.innerHTML = `<div class="bench-grid">${data.benchmarks.map(b => `
            <div class="card" style="padding:18px;">
                <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:8px; margin-bottom:8px;">
                    <div>
                        <h4 style="font-size:15px; font-weight:800;">${escapeAttr(b.title)}</h4>
                        <small style="color:var(--primary-dark); font-weight:600;">${escapeAttr(b.index_name)}</small>
                    </div>
                    <span class="badge badge-success">${b.reduction_pct}% fewer docs</span>
                </div>
                <code class="code-chip" style="display:block; overflow-x:auto; margin-bottom:10px; font-size:11px;">${escapeAttr(b.query)}</code>

                <div class="bench-compare">
                    <div class="bench-side">
                        <span class="detail-label" style="color:var(--danger);">Before Index ($natural)</span>
                        <div style="margin-top:6px; font-size:12px;">
                            <div><strong>Stage:</strong> ${escapeAttr(b.before.stage)}</div>
                            <div><strong>Docs Examined:</strong> ${b.before.docs_examined.toLocaleString()}</div>
                            <div><strong>Keys Examined:</strong> ${b.before.keys_examined.toLocaleString()}</div>
                            <div><strong>Time:</strong> ${b.before.execution_time_ms} ms</div>
                        </div>
                    </div>
                    <div class="bench-side after">
                        <span class="detail-label" style="color:var(--primary-dark);">After Index</span>
                        <div style="margin-top:6px; font-size:12px;">
                            <div><strong>Stage:</strong> ${escapeAttr(b.after.stage)}</div>
                            <div><strong>Docs Examined:</strong> ${b.after.docs_examined.toLocaleString()}</div>
                            <div><strong>Keys Examined:</strong> ${b.after.keys_examined.toLocaleString()}</div>
                            <div><strong>Time:</strong> ${b.after.execution_time_ms} ms</div>
                        </div>
                    </div>
                </div>
            </div>
        `).join("")}</div>`;

        showToast("Live explain() benchmarks completed!", "success");
    } catch (err) {
        container.innerHTML = `<div class="alert alert-error">Benchmark error: ${escapeAttr(err.message)}</div>`;
        showToast("Failed to run explain() benchmark.", "error");
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.textContent = "Run Live explain() Benchmark";
        }
    }
}
