const shippingForm = document.querySelector("#shipping-method");
const shippingTotal = document.querySelector("#shipping-total");

/** Aggiorna il totale mostrato usando il subtotale e la tariffa selezionata. */
function updateShippingTotal() {
  const selection = shippingForm.querySelector('input[name="method"]:checked');
  if (selection) {
    const price = Number(selection.value.split(":")[1]);
    const total = Number(shippingForm.dataset.subtotal) + Number(shippingForm.dataset.packing) + price;
    shippingTotal.value = new Intl.NumberFormat(document.documentElement.lang, {
      style: "currency", currency: "EUR",
    }).format(total);
  }
}

shippingForm.addEventListener("change", updateShippingTotal);
updateShippingTotal();
