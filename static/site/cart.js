const cartContent = document.querySelector("#cart-content");
const cartError = document.querySelector("#cart-update-error");

/** Rende visibili i controlli quantità gestiti dallo script. */
function enableCartControls() {
  for (const button of cartContent.querySelectorAll("[data-cart-step]")) button.hidden = false;
}

enableCartControls();

cartContent.addEventListener("click", (event) => {
  const button = event.target.closest("[data-cart-step]");
  if (!button) return;
  const quantity = button.form.elements.quantity;
  const previous = quantity.value;
  if (button.dataset.cartStep === "1") quantity.stepUp();
  else quantity.stepDown();
  if (quantity.value !== previous) button.form.requestSubmit();
});

cartContent.addEventListener("change", (event) => {
  if (event.target.name === "quantity") event.target.form.requestSubmit();
});

cartContent.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (cartContent.inert) return;

  const form = event.target;
  const data = new FormData(form, event.submitter);
  const focusId = document.activeElement?.id;
  cartContent.inert = true;
  cartContent.setAttribute("aria-busy", "true");
  cartError.hidden = true;

  try {
    const response = await fetch(form.action, { method: "POST", body: data });
    if (!response.ok) throw new Error("Cart update failed");
    const updated = new DOMParser().parseFromString(await response.text(), "text/html");
    const content = updated.querySelector("#cart-content");
    const count = updated.querySelector("#cart-item-count");
    if (!content || !count) throw new Error("Cart response missing");
    document.querySelector("#cart-item-count").textContent = count.textContent;
    document.querySelector("main > .notices")?.remove();
    const notices = updated.querySelector("main > .notices");
    if (notices) document.querySelector("main").prepend(notices);
    cartContent.replaceChildren(...content.childNodes);
    enableCartControls();
  } catch {
    cartError.hidden = false;
  } finally {
    cartContent.inert = false;
    cartContent.removeAttribute("aria-busy");
    if (focusId && document.activeElement === document.body) {
      document.getElementById(focusId)?.focus({ preventScroll: true });
    }
  }
});
