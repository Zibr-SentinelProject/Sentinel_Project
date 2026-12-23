(() => {
  "use strict";

  // These allowlists keep URL fragments from becoming selectors or HTML.
  const tabs = new Set(["all", "open", "pending", "closed"]);
  const quickFilters = new Set(["all", "unassigned", "critical"]);
  const stateIds = { open: "1", pending: "2", closed: "3" };
  const rows = Array.from(document.querySelectorAll(".table tbody tr[data-state]"));
  const tabButtons = Array.from(document.querySelectorAll(".view-tab"));
  const quickSelect = document.getElementById("quick-filter");
  const copyButton = document.getElementById("copy-view-link");
  const copyStatus = document.getElementById("copy-status");

  function readView() {
    const fragment = new URLSearchParams(window.location.hash.slice(1));
    const tab = fragment.get("tab");
    const quick = fragment.get("quick");
    return {
      tab: tabs.has(tab) ? tab : "all",
      quick: quickFilters.has(quick) ? quick : "all",
    };
  }

  function renderView(view) {
    tabButtons.forEach((button) => {
      const selected = button.dataset.tab === view.tab;
      button.setAttribute("aria-pressed", String(selected));
    });
    quickSelect.value = view.quick;
    rows.forEach((row) => {
      const matchesTab = view.tab === "all" || row.dataset.state === stateIds[view.tab];
      const matchesQuick = view.quick === "all"
        || (view.quick === "unassigned" && row.dataset.assigned === "no")
        || (view.quick === "critical" && row.dataset.severity === "4");
      row.hidden = !(matchesTab && matchesQuick);
    });
  }

  function writeView(view) {
    const fragment = new URLSearchParams();
    fragment.set("tab", view.tab);
    fragment.set("quick", view.quick);
    window.history.replaceState(null, "", `${window.location.pathname}${window.location.search}#${fragment}`);
    renderView(view);
  }

  let currentView = readView();
  renderView(currentView);
  tabButtons.forEach((button) => {
    button.addEventListener("click", () => {
      currentView = { ...currentView, tab: button.dataset.tab };
      writeView(currentView);
    });
  });
  quickSelect.addEventListener("change", () => {
    currentView = { ...currentView, quick: quickSelect.value };
    writeView(currentView);
  });
  window.addEventListener("hashchange", () => {
    currentView = readView();
    renderView(currentView);
  });
  copyButton.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(window.location.href);
      copyStatus.textContent = "View link copied.";
    } catch (_error) {
      copyStatus.textContent = "Copy failed. Copy the address from your browser.";
    }
  });
})();
