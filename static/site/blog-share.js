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
      return;
    }

    await navigator.share({ url });
    const response = await fetch(shareForm.action, { method: "POST", body: new FormData(shareForm) });
    if (response.ok) shareForm.querySelector(".blog-share-count").textContent = (await response.json()).shares;
  } catch (error) {
    if (error.name !== "AbortError") shareStatus.textContent = shareForm.dataset.error;
  } finally {
    shareButton.disabled = false;
  }
});
