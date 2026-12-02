/* Main application controller and modal/navigation state */

(() => {
  const state = {
    currentNav: "dashboard",
    selectedProductId: null,
    feedbackFilters: {
      product_id: "",
      source: "",
      sentiment: "",
      category: "",
      page: 1,
    },
    pendingDeleteProductId: null,
  };

  const authView = document.getElementById("auth-view");
  const appShell = document.getElementById("app-shell");
  const pageContent = document.getElementById("page-content");
  const authError = document.getElementById("auth-error");

  const loginForm = document.getElementById("login-form");
  const registerForm = document.getElementById("register-form");
  const tabLogin = document.getElementById("tab-login");
  const tabRegister = document.getElementById("tab-register");

  const productModal = document.getElementById("product-modal");
  const productForm = document.getElementById("product-form");
  const productFormError = document.getElementById("product-form-error");

  const deleteModal = document.getElementById("delete-modal");

  function showAuthScreen(message = "") {
    appShell.classList.add("hidden");
    authView.classList.remove("hidden");
    if (message) {
      authError.textContent = message;
      authError.classList.remove("hidden");
    } else {
      authError.classList.add("hidden");
    }
  }

  function showAppShell(user) {
    authView.classList.add("hidden");
    appShell.classList.remove("hidden");
    document.getElementById("sidebar-user-name").textContent = user.name;
    document.getElementById("sidebar-user-email").textContent = user.email;
  }

  function setActiveNav(navKey) {
    state.currentNav = navKey;
    document.querySelectorAll(".nav-item").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.nav === navKey);
    });
  }

  async function renderCurrentPage() {
    try {
      if (state.currentNav === "dashboard") {
        await PagesModule.renderDashboard(pageContent, {
          onAddProduct: () => openProductModal(null),
          onGoFeedback: () => {
            setActiveNav("feedback");
            renderCurrentPage();
          },
          onOpenProduct: (productId) => {
            state.selectedProductId = productId;
            setActiveNav("products");
            renderCurrentPage();
          },
        });
        return;
      }

      if (state.currentNav === "products") {
        if (state.selectedProductId !== null) {
          await PagesModule.renderProductDetail(pageContent, state.selectedProductId, {
            onBackToProducts: () => {
              state.selectedProductId = null;
              renderCurrentPage();
            },
            onEditProduct: (product) => openProductModal(product),
            onViewProductFeedback: (productId) => {
              state.feedbackFilters = {
                product_id: String(productId),
                source: "",
                sentiment: "",
                category: "",
                page: 1,
              };
              setActiveNav("feedback");
              renderCurrentPage();
            },
          });
        } else {
          await PagesModule.renderProducts(pageContent, {
            onAddProduct: () => openProductModal(null),
            onOpenProduct: (productId) => {
              state.selectedProductId = productId;
              renderCurrentPage();
            },
            onEditProduct: (product) => openProductModal(product),
            onDeleteProduct: (productId, name) => openDeleteModal(productId, name),
          });
        }
        return;
      }

      if (state.currentNav === "feedback") {
        await PagesModule.renderFeedback(pageContent, state.feedbackFilters, (nextFilters) => {
          state.feedbackFilters = nextFilters;
          renderCurrentPage();
        });
        return;
      }

      if (state.currentNav === "monitoring") {
        await PagesModule.renderMonitoring(pageContent);
      }
    } catch (err) {
      pageContent.innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
    }
  }

  /* Product Modal */
  function openProductModal(product) {
    productFormError.classList.add("hidden");
    document.getElementById("product-form-id").value = product ? String(product.id) : "";
    document.getElementById("product-modal-title").textContent = product ? "Edit Product" : "Add Product";
    document.getElementById("product-name").value = product ? product.name : "";
    document.getElementById("product-type").value = product ? product.product_type : "Website";
    document.getElementById("product-description").value = product ? product.description : "";
    document.getElementById("product-url").value = product && product.product_url ? product.product_url : "";
    document.getElementById("product-keywords").value = product && product.keywords ? product.keywords.join(", ") : "";
    productModal.classList.remove("hidden");
  }

  function closeProductModal() {
    productModal.classList.add("hidden");
  }

  function openDeleteModal(productId, name) {
    state.pendingDeleteProductId = productId;
    document.getElementById("delete-modal-message").textContent =
      `Delete "${name}" and all of its collected feedback and AI analysis? This action cannot be undone.`;
    deleteModal.classList.remove("hidden");
  }

  function closeDeleteModal() {
    state.pendingDeleteProductId = null;
    deleteModal.classList.add("hidden");
  }

  /* Event Bindings */
  tabLogin.addEventListener("click", () => {
    tabLogin.classList.add("active");
    tabRegister.classList.remove("active");
    loginForm.classList.remove("hidden");
    registerForm.classList.add("hidden");
    authError.classList.add("hidden");
  });

  tabRegister.addEventListener("click", () => {
    tabRegister.classList.add("active");
    tabLogin.classList.remove("active");
    registerForm.classList.remove("hidden");
    loginForm.classList.add("hidden");
    authError.classList.add("hidden");
  });

  loginForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    authError.classList.add("hidden");
    const email = document.getElementById("login-email").value.trim();
    const password = document.getElementById("login-password").value;
    try {
      const user = await AuthModule.login(email, password);
      showAppShell(user);
      state.selectedProductId = null;
      setActiveNav("dashboard");
      await renderCurrentPage();
    } catch (err) {
      authError.textContent = err.message;
      authError.classList.remove("hidden");
    }
  });

  registerForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    authError.classList.add("hidden");
    const name = document.getElementById("register-name").value.trim();
    const email = document.getElementById("register-email").value.trim();
    const password = document.getElementById("register-password").value;
    try {
      const user = await AuthModule.register(name, email, password);
      showAppShell(user);
      state.selectedProductId = null;
      setActiveNav("dashboard");
      await renderCurrentPage();
      showToast("Account created successfully.", "success");
    } catch (err) {
      authError.textContent = err.message;
      authError.classList.remove("hidden");
    }
  });

  const handleLogout = async () => {
    await AuthModule.logout();
    state.selectedProductId = null;
    showAuthScreen();
  };
  document.getElementById("logout-btn").addEventListener("click", handleLogout);
  document.getElementById("mobile-logout-btn").addEventListener("click", handleLogout);

  window.addEventListener("pm:unauthorized", () => {
    AuthModule.clearSession();
    showAuthScreen("Your session has expired. Please sign in again.");
  });

  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.selectedProductId = null;
      setActiveNav(btn.dataset.nav);
      renderCurrentPage();
    });
  });

  document.getElementById("close-product-modal").addEventListener("click", closeProductModal);
  document.getElementById("cancel-product-modal").addEventListener("click", closeProductModal);
  productForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    productFormError.classList.add("hidden");
    const id = document.getElementById("product-form-id").value;
    const payload = {
      name: document.getElementById("product-name").value.trim(),
      product_type: document.getElementById("product-type").value,
      description: document.getElementById("product-description").value.trim(),
      product_url: document.getElementById("product-url").value.trim() || null,
      keywords: document.getElementById("product-keywords").value,
    };

    try {
      if (id) {
        await apiRequest(`/api/products/${id}`, { method: "PATCH", body: payload });
        showToast("Product updated.", "success");
      } else {
        const created = await apiRequest("/api/products", { method: "POST", body: payload });
        state.selectedProductId = created.id;
        setActiveNav("products");
        showToast("Product registered.", "success");
      }
      closeProductModal();
      await renderCurrentPage();
    } catch (err) {
      productFormError.textContent = err.message;
      productFormError.classList.remove("hidden");
    }
  });

  document.getElementById("close-delete-modal").addEventListener("click", closeDeleteModal);
  document.getElementById("cancel-delete-modal").addEventListener("click", closeDeleteModal);
  document.getElementById("confirm-delete-btn").addEventListener("click", async () => {
    const id = state.pendingDeleteProductId;
    if (!id) return;
    try {
      await apiRequest(`/api/products/${id}`, { method: "DELETE" });
      if (state.selectedProductId === id) {
        state.selectedProductId = null;
      }
      closeDeleteModal();
      showToast("Product deleted.", "success");
      await renderCurrentPage();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  /* Bootstrap */
  (async () => {
    const user = await AuthModule.restoreSession();
    if (!user) {
      showAuthScreen();
      return;
    }
    showAppShell(user);
    await renderCurrentPage();
  })();
})();

