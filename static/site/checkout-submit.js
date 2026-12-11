{
  const waitDialog = document.querySelector("#checkout-wait");
  let submitting = false;

  /** Mostra l’attesa dopo la validazione del browser e blocca gli invii successivi. */
  document.addEventListener("submit", (event) => {
    if (!event.target.matches("form[data-checkout-submit]") || event.defaultPrevented) return;
    if (submitting) {
      event.preventDefault();
      return;
    }
    submitting = true;
    waitDialog.showModal();
  });

  waitDialog.addEventListener("cancel", (event) => event.preventDefault());

  // Ripristina il form anche quando si torna qui dalla pagina di pagamento.
  window.addEventListener("pageshow", () => {
    submitting = false;
    if (waitDialog.open) waitDialog.close();
  });
}
