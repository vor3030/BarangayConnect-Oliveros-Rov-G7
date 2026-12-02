export function mountInteractions() {
  // Accessible password visibility toggles
  const passwordInputs = [...document.querySelectorAll("input[type='password']")];
  const multiplePasswords = passwordInputs.length > 1;

  for (const input of passwordInputs) {
    if (input.closest(".password-control")) continue;

    const wrapper = document.createElement("div");
    wrapper.className = "password-control";
    input.before(wrapper);
    wrapper.append(input);

    const associatedLabel = input.id
      ? document.querySelector(`label[for="${CSS.escape(input.id)}"]`)?.textContent?.trim()
      : "";
    const labelSuffix = multiplePasswords && associatedLabel ? ` (${associatedLabel})` : "";

    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "password-toggle";
    toggle.textContent = "Show";
    toggle.setAttribute("aria-label", `Show characters for this field${labelSuffix}`);
    if (input.id) toggle.setAttribute("aria-controls", input.id);
    toggle.setAttribute("aria-pressed", "false");
    toggle.addEventListener("click", () => {
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      toggle.textContent = show ? "Hide" : "Show";
      toggle.setAttribute("aria-label", `${show ? "Hide" : "Show"} characters for this field${labelSuffix}`);
      toggle.setAttribute("aria-pressed", String(show));
    });
    wrapper.append(toggle);
  }

  // Unsaved-changes guard on multi-field edit/create forms
  const dirtyForms = new Set();
  for (const form of document.querySelectorAll("form[data-warn-unsaved]")) {
    const markDirty = () => dirtyForms.add(form);
    form.addEventListener("input", markDirty, { once: true });
    form.addEventListener("change", markDirty, { once: true });
    form.addEventListener("submit", () => dirtyForms.delete(form));
  }
  if (document.querySelector("form[data-warn-unsaved]")) {
    window.addEventListener("beforeunload", (event) => {
      if (dirtyForms.size > 0) {
        event.preventDefault();
      }
    });
  }

  // Progressive pending-state label + double-submit prevention on POST forms
  for (const form of document.querySelectorAll("form[method='post'], form[method='POST']")) {
    form.addEventListener("submit", (event) => {
      if (form.dataset.submitting === "true") {
        event.preventDefault();
        return;
      }
      form.dataset.submitting = "true";
      const submitter = event.submitter || form.querySelector("button[type='submit']");
      if (submitter && submitter.dataset.pendingLabel) {
        submitter.setAttribute("aria-busy", "true");
        submitter.textContent = submitter.dataset.pendingLabel;
      }
    });
  }

  // Declarative CSP-safe handlers (no inline onclick/onchange attributes)
  for (const button of document.querySelectorAll("[data-print-page]")) {
    button.addEventListener("click", () => window.print());
  }
  for (const control of document.querySelectorAll("[data-auto-submit]")) {
    control.addEventListener("change", () => control.form?.requestSubmit());
  }

  document.querySelector("[data-error-summary]")?.focus({ preventScroll: false });
  document.documentElement.dataset.interactionsReady = "true";
}
