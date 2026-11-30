const videoLink = document.querySelector(".hero-video-link");
const videoContainer = document.querySelector(".hero-video");
const videoToggle = document.createElement("button");

videoToggle.type = "button";
videoToggle.className = videoLink.className;
videoToggle.setAttribute("aria-label", "YouTube");
videoToggle.setAttribute("aria-pressed", "false");
videoToggle.textContent = videoLink.textContent;
videoLink.replaceWith(videoToggle);

/** Avvia o interrompe il video rimuovendo il player quando viene fermato. */
function toggleHeroVideo() {
  const playing = videoToggle.getAttribute("aria-pressed") === "true";
  if (playing) {
    videoContainer.replaceChildren();
  } else {
    const player = document.createElement("iframe");
    player.title = "YouTube";
    player.src = videoLink.dataset.embed;
    player.allow = "autoplay; encrypted-media";
    player.tabIndex = -1;
    videoContainer.append(player);
  }
  videoToggle.setAttribute("aria-pressed", String(!playing));
  videoToggle.textContent = playing ? videoLink.textContent : "■ YouTube";
}

videoToggle.addEventListener("click", toggleHeroVideo);
