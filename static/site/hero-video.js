const heroVideo = document.querySelector(".hero-video");
const videoToggle = document.querySelector(".hero-video-toggle");
const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
const videoId = "0BaCcUcnoLc";

/** Carica il player YouTube dopo il caricamento della pagina e avvia il video muto. */
function loadHeroVideo() {
  if (reducedMotion.matches) return;

  window.onYouTubeIframeAPIReady = () => {
    const player = new YT.Player("hero-player", {
      host: "https://www.youtube-nocookie.com",
      videoId,
      playerVars: {
        origin: window.location.origin,
        playsinline: 1,
        loop: 1,
        playlist: videoId,
        controls: 0,
        disablekb: 1,
      },
      events: {
        onReady({ target }) {
          target.getIframe().tabIndex = -1;
          target.mute();
          if (!reducedMotion.matches) target.playVideo();
        },
        onStateChange({ data }) {
          // Il caricamento dell'iframe può precedere di molto il primo fotogramma.
          if (data === YT.PlayerState.PLAYING) {
            heroVideo.classList.add("is-playing");
            videoToggle.hidden = false;
            videoToggle.setAttribute("aria-pressed", "true");
          } else if (data === YT.PlayerState.PAUSED || data === YT.PlayerState.ENDED) {
            videoToggle.setAttribute("aria-pressed", "false");
          }
        },
        onError() {
          heroVideo.classList.remove("is-playing");
          videoToggle.hidden = true;
        },
      },
    });

    videoToggle.addEventListener("click", () => {
      if (videoToggle.getAttribute("aria-pressed") === "true") player.pauseVideo();
      else player.playVideo();
    });
    reducedMotion.addEventListener("change", (event) => {
      if (event.matches && typeof player.pauseVideo === "function") player.pauseVideo();
    });
  };

  const api = document.createElement("script");
  api.src = "https://www.youtube.com/iframe_api";
  document.head.append(api);
}

window.addEventListener("load", loadHeroVideo, { once: true });
