const checkoutDetails = document.querySelector("form[data-localities-url]");
const savedAddressSelect = checkoutDetails.elements.saved_address;
const addresses = document.querySelector("#checkout-saved-addresses");

/** Aggiorna la visibilità e l’invio dei campi in base alle opzioni selezionate. */
function updateBillingFields() {
  const type = checkoutDetails.elements.customer_type.value;
  for (const section of checkoutDetails.querySelectorAll("[data-billing-type], [data-billing-address]")) {
    section.hidden = section.hasAttribute("data-billing-address")
      ? !checkoutDetails.elements.separate_billing.checked
      : section.dataset.billingType !== type;
    for (const input of section.querySelectorAll("input, select")) input.disabled = section.hidden;
  }
}

/** Aggiorna l’obbligatorietà dei codici in base al paese di fatturazione effettivo. */
function updateFiscalRequirements() {
  const fields = checkoutDetails.elements;
  const country = fields.separate_billing.checked ? fields.billing_country : fields.shipping_country;
  for (const marker of checkoutDetails.querySelectorAll("[data-required-in-italy]")) {
    const input = fields.namedItem(marker.dataset.requiredInItaly);
    const required = country.value === "IT" && !input.disabled;
    input.required = required;
    marker.hidden = !required;
  }
}

checkoutDetails.addEventListener("change", (event) => {
  if (event.target.name === "customer_type" || event.target.name === "separate_billing") updateBillingFields();
  if (["customer_type", "separate_billing", "shipping_country", "billing_country"].includes(event.target.name)) {
    updateFiscalRequirements();
  }
});

if (savedAddressSelect && addresses) {
  const addressValues = JSON.parse(addresses.textContent);
  savedAddressSelect.addEventListener("change", () => {
    const address = addressValues[savedAddressSelect.value];
    if (!address) return;
    for (const [name, value] of Object.entries(address)) {
      const field = checkoutDetails.elements.namedItem(name);
      if (!field) continue;
      if (field.type === "checkbox") field.checked = value;
      else field.value = value;
    }
    updateBillingFields();
    updateFiscalRequirements();
    checkoutDetails.dispatchEvent(new Event("address:loaded"));
  });
}

updateBillingFields();
updateFiscalRequirements();
