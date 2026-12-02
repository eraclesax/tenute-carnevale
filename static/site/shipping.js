/** Carica i preventivi dopo la pagina e restituisce il pannello del checkout. */
async function loadShippingPanel() {
  const panel = document.querySelector("#shipping-quote-panel");
  if (!panel.dataset.quoteUrl) return panel;
  const status = document.querySelector("#shipping-quote-status");
  const retry = document.querySelector("#shipping-quote-retry");
  try {
    const response = await fetch(panel.dataset.quoteUrl, {cache: "no-store"});
    if (response.redirected) {
      window.location.assign(response.url);
      return null;
    }
    if (!response.ok) throw new Error("Shipping quote request failed");
    const page = new DOMParser().parseFromString(await response.text(), "text/html");
    const updated = page.querySelector("#shipping-quote-panel");
    if (!updated) throw new Error("Shipping quote panel missing");
    panel.replaceChildren(...updated.childNodes);
    status.hidden = true;
  } catch {
    status.hidden = true;
    retry.hidden = false;
  }
  panel.hidden = false;
  return panel;
}

/** Mostra sulla mappa il punto attivo, con la posizione verificata prima di generare l’URL. */
function showLockerMap(map, point) {
  const latitude = Number(point?.latitude);
  const longitude = Number(point?.longitude);
  if (point?.latitude == null || point?.latitude === "" || point?.longitude == null || point?.longitude === "" ||
      !Number.isFinite(latitude) || !Number.isFinite(longitude) || Math.abs(latitude) > 85 || Math.abs(longitude) > 180) {
    map.hidden = true;
    if (map.hasAttribute("src")) map.removeAttribute("src");
    return;
  }
  const query = new URLSearchParams({
    bbox: [longitude - .007, latitude - .004, longitude + .007, latitude + .004].join(","),
    layer: "mapnik",
    marker: [latitude, longitude].join(","),
  });
  const url = `https://www.openstreetmap.org/export/embed.html?${query}`;
  if (map.src !== url) map.src = url;
  map.hidden = false;
}

/** Collega la scelta di spedizione ai recapiti del locker, ai pagamenti e al totale. */
function setupShippingForm(panel) {
  const shippingForm = panel.querySelector("#shipping-method");
  const shippingTotal = panel.querySelector("#shipping-total");
  if (!shippingTotal) return;
  const quotes = JSON.parse(panel.querySelector("#shipping-quote-details").textContent);
  const paymentInputs = [...shippingForm.querySelectorAll('input[name="payment"]')];
  const paymentOptions = panel.querySelector("#shipping-payment-options");
  const lockerPanel = panel.querySelector("#shipping-locker");
  const lockerSelect = panel.querySelector("#shipping-locker-point");
  const lockerMap = panel.querySelector("#shipping-locker-map");
  const lockerAddress = panel.querySelector("#shipping-locker-address");
  const money = new Intl.NumberFormat(document.documentElement.lang, {style: "currency", currency: "EUR"});
  const methodInputs = [...shippingForm.querySelectorAll('input[name="method"]')];
  if (!methodInputs.some(input => input.checked)) {
    const initial = methodInputs.find(input => input.value === shippingForm.dataset.initialMethod);
    if (initial) initial.checked = true;
  }

  let previousLockerQuote;
  /** Mostra i punti della tariffa selezionata e aggiorna la mappa alla scelta del cliente. */
  function updateLocker(quote) {
    const points = [...(quote?.points || [])].sort((a, b) => {
      const first = Number(a.distance_km ?? Infinity);
      const second = Number(b.distance_km ?? Infinity);
      return first - second;
    });
    lockerPanel.hidden = !points.length;
    lockerSelect.disabled = !points.length;
    lockerSelect.required = Boolean(points.length);
    if (previousLockerQuote !== quote) {
      previousLockerQuote = quote;
      lockerSelect.replaceChildren(lockerSelect.options[0]);
      for (const point of points) {
        const locality = [point.postcode, point.city].filter(Boolean).join(" ");
        const distance = point.distance_km == null ? "" : `${point.distance_km} km`;
        const label = [point.name || point.id, point.address, locality, distance].filter(Boolean).join(" · ");
        lockerSelect.add(new Option(label, point.id));
      }
      lockerSelect.value = quote?.delivery_point_id || "";
      if (lockerSelect.selectedIndex < 0) lockerSelect.selectedIndex = 0;
    }
    const selected = points.find(point => point.id === lockerSelect.value);
    lockerAddress.textContent = selected ? lockerSelect.selectedOptions[0].textContent : "";
    showLockerMap(lockerMap, selected || points.find(point => point.latitude != null && point.longitude != null));
  }

  /** Aggiorna i metodi di pagamento e il totale usando la tariffa selezionata. */
  function updateShippingTotal() {
    const selection = shippingForm.querySelector('input[name="method"]:checked');
    const quote = selection ? quotes[selection.value] : null;
    const available = paymentInputs.filter((input) => {
      const enabled = quote ? quote.payments.includes(input.value) : !input.value.startsWith("cash_on_delivery");
      input.disabled = !enabled;
      input.closest("label").hidden = !enabled;
      input.required = false;
      if (!enabled) input.checked = false;
      return enabled;
    });
    const hasPayment = available.length > 0;
    if (paymentOptions) paymentOptions.hidden = !hasPayment;
    panel.querySelector("#shipping-no-payment").hidden = hasPayment;
    panel.querySelector("#shipping-pay-label").hidden = !hasPayment;
    panel.querySelector("#shipping-save-label").hidden = hasPayment;
    if (hasPayment) available[0].required = Boolean(quote);
    if (quote && available.length === 1) available[0].checked = true;
    shippingTotal.value = quote ? money.format(Number(quote.base_total)) : "—";
    updateLocker(quote);
  }

  shippingForm.addEventListener("change", updateShippingTotal);
  updateShippingTotal();
}

loadShippingPanel().then(panel => {
  if (panel) setupShippingForm(panel);
});
