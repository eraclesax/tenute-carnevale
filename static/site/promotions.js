/** Aggiorna i contatori delle offerte visibili, comprese le sezioni caricate in asincrono. */
function updatePromotionCountdowns() {
  const format = new Intl.NumberFormat(document.documentElement.lang);
  for (const element of document.querySelectorAll("[data-promotion-countdown]")) {
    const remaining = Date.parse(element.dataset.promotionCountdown) - Date.now();
    const days = Math.floor(Math.max(0, remaining) / 86400000);
    const clock = new Date(Math.max(0, remaining)).toISOString().slice(11, 19);
    let output = element.querySelector("output");
    if (!output) {
      output = document.createElement("output");
      element.append(" · ", output);
    }
    output.value = days ? `${format.format(days)}d ${clock}` : clock;
  }
}

updatePromotionCountdowns();
window.setInterval(updatePromotionCountdowns, 1000);
