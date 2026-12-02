import {
  ArcElement,
  BarController,
  BarElement,
  CategoryScale,
  Chart,
  DoughnutController,
  Filler,
  Legend,
  LineController,
  LineElement,
  LinearScale,
  PointElement,
  Tooltip,
} from "chart.js";

Chart.register(
  ArcElement,
  BarController,
  BarElement,
  CategoryScale,
  DoughnutController,
  Filler,
  Legend,
  LineController,
  LineElement,
  LinearScale,
  PointElement,
  Tooltip
);

export function mountAnalyticsCharts(reducedMotion) {
  const root = document.querySelector("[data-analytics-dashboard]");
  const payloadEl = document.getElementById("analytics-chart-data");
  if (!root || !payloadEl) return;

  let payload;
  try {
    payload = JSON.parse(payloadEl.textContent || "{}");
  } catch {
    return;
  }

  const styles = getComputedStyle(document.documentElement);
  const maroon = styles.getPropertyValue("--bc-maroon").trim() || "#800000";
  const maroonDeep = styles.getPropertyValue("--bc-maroon-deep").trim() || "#5e0000";
  const gold = styles.getPropertyValue("--bc-gold").trim() || "#f4b400";
  const success = styles.getPropertyValue("--bc-success").trim() || "#135334";
  const error = styles.getPropertyValue("--bc-error").trim() || "#9e1c1c";
  const surface = styles.getPropertyValue("--bc-surface").trim() || "#ffffff";
  const border = styles.getPropertyValue("--bc-border").trim() || "#ddd5ce";
  const ink = styles.getPropertyValue("--bc-ink").trim() || "#1f1616";
  const muted = styles.getPropertyValue("--bc-muted").trim() || "#5e5050";

  const animOption = () => (reducedMotion.matches ? false : { duration: 350 });
  const charts = [];

  const docCanvas = document.querySelector("[data-chart='document-types']");
  if (docCanvas && payload.documentTypes) {
    docCanvas.parentElement.hidden = false;
    charts.push(
      new Chart(docCanvas, {
        type: "bar",
        data: {
          labels: payload.documentTypes.labels,
          datasets: [
            {
              label: "Requests",
              data: payload.documentTypes.values,
              backgroundColor: maroon,
              hoverBackgroundColor: maroonDeep,
              borderRadius: 6,
              maxBarThickness: 38,
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          animation: animOption(),
          plugins: {
            legend: { display: false },
            tooltip: { enabled: true },
          },
          scales: {
            x: {
              ticks: { color: muted, font: { size: 11 } },
              grid: { display: false },
            },
            y: {
              beginAtZero: true,
              ticks: { precision: 0, color: muted },
              grid: { color: border },
            },
          },
        },
      })
    );
  }

  const regCanvas = document.querySelector("[data-chart='registration-trend']");
  if (regCanvas && payload.registrationTrend) {
    regCanvas.parentElement.hidden = false;
    charts.push(
      new Chart(regCanvas, {
        type: "line",
        data: {
          labels: payload.registrationTrend.labels,
          datasets: [
            {
              label: "New residents",
              data: payload.registrationTrend.values,
              borderColor: maroon,
              backgroundColor: "rgba(128, 0, 0, 0.12)",
              pointBackgroundColor: gold,
              pointBorderColor: maroon,
              pointBorderWidth: 2,
              pointRadius: 4,
              fill: true,
              tension: 0.25,
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          animation: animOption(),
          plugins: {
            legend: { display: false },
            tooltip: { enabled: true },
          },
          scales: {
            x: {
              ticks: { color: muted },
              grid: { display: false },
            },
            y: {
              beginAtZero: true,
              ticks: { precision: 0, color: muted },
              grid: { color: border },
            },
          },
        },
      })
    );
  }

  const statusCanvas = document.querySelector("[data-chart='concern-statuses']");
  if (statusCanvas && payload.concernStatuses) {
    statusCanvas.parentElement.hidden = false;
    charts.push(
      new Chart(statusCanvas, {
        type: "doughnut",
        data: {
          labels: payload.concernStatuses.labels,
          datasets: [
            {
              data: payload.concernStatuses.values,
              backgroundColor: [gold, maroon, success, error],
              borderColor: surface,
              borderWidth: 2,
            },
          ],
        },
        options: {
          cutout: "62%",
          responsive: true,
          maintainAspectRatio: false,
          animation: animOption(),
          plugins: {
            legend: {
              position: "bottom",
              labels: { color: ink, boxWidth: 12, padding: 12 },
            },
            tooltip: { enabled: true },
          },
        },
      })
    );
  }

  const catCanvas = document.querySelector("[data-chart='concern-categories']");
  if (catCanvas && payload.concernCategories) {
    catCanvas.parentElement.hidden = false;
    charts.push(
      new Chart(catCanvas, {
        type: "bar",
        data: {
          labels: payload.concernCategories.labels,
          datasets: [
            {
              label: "Concerns",
              data: payload.concernCategories.values,
              backgroundColor: gold,
              borderColor: maroon,
              borderWidth: 1,
              borderRadius: 6,
              maxBarThickness: 28,
            },
          ],
        },
        options: {
          indexAxis: "y",
          responsive: true,
          maintainAspectRatio: false,
          animation: animOption(),
          plugins: {
            legend: { display: false },
            tooltip: { enabled: true },
          },
          scales: {
            x: {
              beginAtZero: true,
              ticks: { precision: 0, color: muted },
              grid: { color: border },
            },
            y: {
              ticks: { color: muted, font: { size: 11 } },
              grid: { display: false },
            },
          },
        },
      })
    );
  }

  root.dataset.analyticsChartsReady = "true";

  reducedMotion.addEventListener("change", () => {
    const nextAnim = animOption();
    charts.forEach((chart) => {
      chart.options.animation = nextAnim;
      chart.update("none");
    });
  });
}
