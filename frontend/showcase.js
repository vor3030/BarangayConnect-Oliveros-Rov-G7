export function mountShowcase() {
  const root = document.querySelector("[data-showcase]");
  if (!root) return;

  root.dataset.showcaseReady = "true";
  root.dataset.showcaseSettled = "true";
}
