const shareForm = document.querySelector(".blog-share");
const shareButton = shareForm.querySelector("button");
const shareStatus = document.querySelector(".blog-share-status");

if (navigator.share || navigator.clipboard) shareButton.disabled = false;

shareForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  shareButton.disabled = true;
  shareStatus.textContent = "";
  try {
    const url = new URL(shareForm.dataset.link, window.location.origin).href;
    if (navigator.share) {
      await navigator.share({ url });
    } else {
      await navigator.clipboard.writeText(url);
      shareStatus.textContent = shareForm.dataset.copied;
    }
  } catch (error) {
    if (error.name !== "AbortError") shareStatus.textContent = shareForm.dataset.error;
    shareButton.disabled = false;
    return;
  }

  try {
    const response = await fetch(shareForm.action, { method: "POST", body: new FormData(shareForm) });
    if (response.ok) shareButton.querySelector("span").textContent = (await response.json()).shares;
  } finally {
    shareButton.disabled = false;
  }
});
