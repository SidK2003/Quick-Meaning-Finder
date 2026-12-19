const choices = document.querySelector(".choices");
const buttons = choices.querySelectorAll("button");
const captions = document.querySelectorAll(".captions p");

buttons.forEach((button) => {
  button.addEventListener("click", () => {
    buttons.forEach((option, index) => {
      const active = option === button;
      option.setAttribute("aria-pressed", String(active));
      document.getElementById(option.getAttribute("aria-controls")).hidden = !active;
      captions[index].hidden = !active;
    });
  });
});
choices.hidden = false;

// The ordinary link also works without JavaScript. Fetch the film only on demand.
const watch = document.querySelector(".watch");
const dialog = document.querySelector("dialog");
const film = dialog.querySelector("video");

if (dialog.showModal && film.canPlayType("video/mp4")) {
  watch.addEventListener("click", (event) => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (!film.src) film.src = watch.href;
    dialog.showModal();
    film.play().catch(() => {
      // Native controls remain available if autoplay is blocked.
    });
  });
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });
  dialog.addEventListener("close", () => {
    film.pause();
    film.currentTime = 0;
  });
}
