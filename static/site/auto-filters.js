for (const form of document.querySelectorAll("form[data-auto-filter]")) {
  form.addEventListener("change", () => form.requestSubmit());
}
