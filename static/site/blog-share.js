const shareForm = document.querySelector(".blog-share");
const shareButton = shareForm.querySelector("button");
const shareStatus = document.querySelector(".blog-share-status");
const nativeShare = typeof navigator.share === "function";

if (!nativeShare && navigator.clipboard) {
  shareForm.querySelector(".blog-share-label").textContent = shareForm.dataset.copyLabel;
}
if (nativeShare || navigator.clipboard) shareButton.disabled = false;

shareForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  shareButton.disabled = true;
  shareStatus.textContent = "";
  try {
    const url = new URL(shareForm.dataset.link, window.location.origin).href;
    if (!nativeShare) {
      await navigator.clipboard.writeText(url);
      shareStatus.textContent = shareForm.dataset.copied;
    } else {
      await navigator.share({ url });
    }
    const response = await fetch(shareForm.action, { method: "POST", body: new FormData(shareForm) });
    if (!response.ok) throw new Error("Share count update failed");
    shareForm.querySelector(".blog-share-count").textContent = (await response.json()).shares;
  } catch (error) {
    if (error.name !== "AbortError") shareStatus.textContent = shareForm.dataset.error;
  } finally {
    shareButton.disabled = false;
  }
});

const likeForm = document.querySelector(".reaction-like");
const likeButton = likeForm.querySelector("button");
likeForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (likeButton.disabled) return;
  likeButton.disabled = true;
  shareStatus.textContent = "";
  try {
    const response = await fetch(likeForm.action, {
      method: "POST",
      body: new FormData(likeForm),
      headers: { Accept: "application/json" },
    });
    if (!response.ok) throw new Error("Like update failed");
    likeButton.querySelector(".reaction-like-count").textContent = (await response.json()).likes;
    likeButton.setAttribute("aria-pressed", "true");
  } catch {
    shareStatus.textContent = likeForm.dataset.error;
    likeButton.disabled = false;
  }
});
