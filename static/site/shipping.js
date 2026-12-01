const shippingForm = document.querySelector("#shipping-method");
const shippingTotal = document.querySelector("#shipping-total");
const quotes = JSON.parse(document.querySelector("#shipping-quote-details").textContent);
const paymentInputs = [...shippingForm.querySelectorAll('input[name="payment"]')];
const paymentOptions = document.querySelector("#shipping-payment-options");
const feeRow = document.querySelector("#shipping-payment-fee");
const feeOutput = document.querySelector("#shipping-fee");
const money = new Intl.NumberFormat(document.documentElement.lang, {style: "currency", currency: "EUR"});

/** Aggiorna i metodi, il supplemento e il totale usando il preventivo della tariffa selezionata. */
function updateShippingTotal() {
  const selection = shippingForm.querySelector('input[name="method"]:checked');
  const quote = selection ? quotes[selection.value] : null;
  const available = paymentInputs.filter((input) => {
    const enabled = quote ? quote.payments.includes(input.value) : input.value !== "cash_on_delivery";
    input.disabled = !enabled;
    input.closest("label").hidden = !enabled;
    input.required = false;
    if (!enabled) input.checked = false;
    return enabled;
  });
  const hasPayment = available.length > 0;
  if (paymentOptions) paymentOptions.hidden = !hasPayment;
  document.querySelector("#shipping-no-payment").hidden = hasPayment;
  document.querySelector("#shipping-pay-label").hidden = !hasPayment;
  document.querySelector("#shipping-save-label").hidden = hasPayment;

  if (hasPayment) available[0].required = Boolean(quote);
  if (quote && available.length === 1) available[0].checked = true;
  const cashSelected = available.some((input) => input.checked && input.value === "cash_on_delivery");
  const fee = cashSelected ? Number(quote.fee) : 0;
  feeRow.hidden = !cashSelected;
  feeRow.style.display = cashSelected ? "" : "none";
  if (cashSelected) feeOutput.value = money.format(fee);
  shippingTotal.value = quote ? money.format(Number(quote.base_total) + fee) : "—";
}

shippingForm.addEventListener("change", updateShippingTotal);
updateShippingTotal();
