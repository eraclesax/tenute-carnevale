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
  const status = form.closest(".product-card").querySelector(".catalog-add-status");
  const checkout = form.querySelector(".catalog-checkout");
  const hadFocus = document.activeElement === button;
  const label = button.textContent;
  button.textContent = form.dataset.loading;
  button.disabled = true;
  status.textContent = "";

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
      button.hidden = true;
      checkout.hidden = false;
      if (hadFocus && document.activeElement === document.body) checkout.focus({ preventScroll: true });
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
