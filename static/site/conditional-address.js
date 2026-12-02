for (const form of document.querySelectorAll("form[data-localities-url]")) {
  for (const prefix of ["shipping", "billing"]) {
    const country = form.elements.namedItem(prefix + "_country");
    const postal = form.elements.namedItem(prefix + "_postal_code");
    const city = form.elements.namedItem(prefix + "_city");
    const province = form.elements.namedItem(prefix + "_region");
    const label = city.labels[0];
    const select = document.createElement("select");
    const status = document.createElement("small");
    select.id = city.id + "_options";
    select.required = true;
    select.setAttribute("aria-describedby", select.id + "_status");
    status.id = select.id + "_status";
    status.setAttribute("role", "status");
    city.after(select, status);
    let lookup;

    /** Usa la località selezionata per compilare i due campi inviati al server. */
    function applySelection() {
      const option = select.selectedOptions[0];
      city.value = option?.dataset.city || "";
      province.value = option?.dataset.province || "";
    }

    /** Attiva i campi guidati per l’Italia e carica le località per il CAP corrente. */
    async function refresh(preserve) {
      lookup?.abort();
      const italian = country.value === "IT";
      const wasItalian = city.hidden;
      city.hidden = italian;
      select.hidden = status.hidden = !italian;
      select.disabled = !italian || Boolean(select.closest("[data-billing-address][hidden]"));
      city.required = !italian;
      province.readOnly = italian;
      postal.inputMode = italian ? "numeric" : "";
      label.htmlFor = italian ? select.id : city.id;
      if (!preserve && (italian || wasItalian)) city.value = province.value = "";
      status.textContent = "";
      if (!italian) return;

      select.replaceChildren(new Option(form.dataset.localityPlaceholder, ""));
      const code = postal.value.trim();
      if (!/^[0-9]{5}$/.test(code)) return;

      const controller = new AbortController();
      lookup = controller;
      try {
        const response = await fetch(form.dataset.localitiesUrl.replace("00000", code), {signal: controller.signal});
        if (!response.ok) throw new Error("CAP lookup failed");
        const {localities} = await response.json();
        if (controller.signal.aborted) return;
        for (const [index, row] of localities.entries()) {
          const duplicate = localities.some((other) => other !== row && other.city === row.city);
          const option = new Option(duplicate ? row.city + " · " + row.province : row.city, String(index));
          option.dataset.city = row.city;
          option.dataset.province = row.province;
          select.add(option);
          if (city.value === row.city && (!duplicate || province.value === row.province)) {
            select.value = option.value;
          }
        }
        if (localities.length === 1) select.selectedIndex = 1;
        applySelection();
        if (!localities.length) status.textContent = form.dataset.localityNotFound;
      } catch (error) {
        if (!controller.signal.aborted) status.textContent = form.dataset.localityError;
      }
    }

    select.addEventListener("change", applySelection);
    country.addEventListener("change", () => refresh(false));
    postal.addEventListener("input", () => refresh(false));
    form.addEventListener("address:loaded", () => refresh(true));
    form.addEventListener("change", (event) => {
      if (event.target.name === "separate_billing") {
        select.disabled = select.hidden || Boolean(select.closest("[data-billing-address][hidden]"));
      }
    });
    refresh(true);
  }
}
