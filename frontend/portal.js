import Alpine from "alpinejs";
import "./fonts.css";
import { mountInteractions } from "./interactions.js";

Alpine.data("dashboardFilter", () => ({
  status: "all",
  docType: "all",
  query: "",
  visibleCount: 0,

  init() {
    this.$nextTick(() => this.syncCount());
    this.$watch("status", () => this.$nextTick(() => this.syncCount()));
    this.$watch("docType", () => this.$nextTick(() => this.syncCount()));
    this.$watch("query", () => this.$nextTick(() => this.syncCount()));
  },

  matches(itemStatus, searchText, itemDocType = "") {
    if (this.status !== "all" && itemStatus !== this.status) return false;
    if (this.docType !== "all" && itemDocType && itemDocType !== this.docType) return false;
    const term = this.query.trim().toLowerCase();
    if (!term) return true;
    return String(searchText || "").toLowerCase().includes(term);
  },

  syncCount() {
    const items = this.$root.querySelectorAll("[data-filter-item]");
    let count = 0;
    items.forEach((el) => {
      if (
        this.matches(
          el.dataset.filterStatus || "",
          el.dataset.filterSearch || "",
          el.dataset.filterType || ""
        )
      ) {
        count += 1;
      }
    });
    this.visibleCount = count;
  },

  reset() {
    this.status = "all";
    this.docType = "all";
    this.query = "";
  },
}));

Alpine.data("reviewPresets", () => ({
  applyPreset(statusValue, remarkText) {
    const statusSelect = this.$root.querySelector("select[name='status']");
    const remarksField = this.$root.querySelector("textarea[name='staff_remarks']");
    if (statusSelect && statusValue) {
      const hasOption = [...statusSelect.options].some((opt) => opt.value === statusValue);
      if (hasOption) statusSelect.value = statusValue;
    }
    if (remarksField) {
      remarksField.value = remarkText;
      remarksField.focus();
    }
  },
}));

Alpine.start();
mountInteractions();

const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

if (document.querySelector("[data-account-chart]")) {
  import("./account-chart.js")
    .then(({ mountAccountChart }) => mountAccountChart(reducedMotion))
    .catch(() => {});
}

if (document.querySelector("[data-analytics-dashboard]")) {
  import("./analytics-charts.js")
    .then(({ mountAnalyticsCharts }) => mountAnalyticsCharts(reducedMotion))
    .catch(() => {});
}

if (document.querySelector("[data-showcase]")) {
  import("./showcase.js")
    .then(({ mountShowcase }) => mountShowcase())
    .catch(() => {});
}
