const catalog = document.querySelector(".catalog-product-cards");
const cartCount = document.querySelector("#cart-item-count");
let addingToCart = false;

catalog.addEventListener("submit", async (event) => {
  const form = event.target;
  if (!form.matches(".catalog-add")) return;

  event.preventDefault();
  // Una richiesta alla volta evita di sovrascrivere il carrello della stessa sessione.
  if (addingToCart) return;
  addingToCart = true;
  const button = form.querySelector('button[type="submit"]');
  const status = form.querySelector(".catalog-add-status");
  const actions = form.querySelector(".catalog-add-actions");
  const label = button.textContent;
  button.textContent = form.dataset.loading;
  button.disabled = true;
  status.textContent = "";
  actions.hidden = true;

  try {
    const response = await fetch(form.action, {
      method: "POST",
      body: new FormData(form),
      headers: { Accept: "application/json" },
    });
    const data = await response.json();
    status.classList.toggle("is-error", !response.ok);
    status.textContent = data.message;
    if (response.ok) {
      cartCount.textContent = data.cart_count;
      actions.hidden = false;
    }
  } catch {
    status.classList.add("is-error");
    status.textContent = form.dataset.error;
  } finally {
    button.textContent = label;
    button.disabled = false;
    addingToCart = false;
  }
});

catalog.addEventListener("click", (event) => {
  const button = event.target.closest(".catalog-add-continue");
  if (!button) return;
  const form = button.form;
  form.querySelector(".catalog-add-actions").hidden = true;
  form.querySelector('button[type="submit"]').focus();
});
