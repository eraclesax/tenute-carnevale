document.addEventListener("DOMContentLoaded", () => {
  const form = document.querySelector("#content-main > form");
  if (!form) return;

  const languages = {it: "Italiano", en: "English", da: "Dansk", de: "Deutsch"};
  /** Restituisce il campo, la cella e la lingua di ciascuna traduzione nel form. */
  const cells = () => [...form.querySelectorAll(".mt")].flatMap((field) => {
    const translationClass = [...field.classList].find((name) => name.startsWith("mt-field-"));
    const locale = translationClass?.split("-").at(-1);
    const cell = field.closest("td, .fieldBox, .form-row");
    return cell && Object.hasOwn(languages, locale) ? [{cell, locale, field}] : [];
  });
  if (!cells().length) return;

  const controls = document.createElement("div");
  controls.className = "translation-language-controls";
  const label = document.createElement("label");
  label.htmlFor = "admin-translation-language";
  label.textContent = "Lingua dei contenuti";
  const select = document.createElement("select");
  select.id = label.htmlFor;
  for (const [locale, title] of Object.entries(languages)) {
    select.add(new Option(title, locale));
  }
  controls.append(label, select);
  form.before(controls);

  /** Mostra la lingua selezionata e mantiene visibili i campi con errori. */
  function showLanguage() {
    const tableHeaders = new Map();
    for (const {cell, locale, field} of cells()) {
      const visible = locale === select.value || Boolean(cell.querySelector(".errorlist"));
      cell.classList.toggle("translation-language-hidden", !visible);
      const header = cell.closest("table")?.querySelector(`thead .column-${CSS.escape(field.name.split("-").at(-1))}`);
      if (header) tableHeaders.set(header, Boolean(tableHeaders.get(header)) || visible);
    }
    for (const [header, visible] of tableHeaders) {
      header.classList.toggle("translation-language-hidden", !visible);
    }
  }

  select.addEventListener("change", showLanguage);
  document.addEventListener("formset:added", showLanguage);
  showLanguage();
});
