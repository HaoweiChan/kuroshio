(() => {
  if (!window.isSecureContext || !/^https?:$/.test(location.protocol)) return;
  const root = new URL(".", document.currentScript.src);
  const standalone = matchMedia("(display-mode: standalone)");
  const button = document.querySelector("#install-app");
  const dialog = document.querySelector("#install-help");
  let pending;
  let installed = false;
  function sync() {
    button.hidden = installed || standalone.matches || navigator.standalone === true;
    if (button.hidden && dialog.open) dialog.close();
  }
  sync();
  standalone.addEventListener("change", sync);
  window.addEventListener("beforeinstallprompt", event => {
    event.preventDefault();
    pending = event;
  });
  window.addEventListener("appinstalled", () => {
    installed = true;
    pending = null;
    sync();
  });
  button.addEventListener("click", async () => {
    const prompt = pending;
    pending = null;
    if (prompt) {
      button.disabled = true;
      try {
        await prompt.prompt();
        await prompt.userChoice;
        return;
      } catch {
        // Some in-app browsers expose the event but block the OS prompt.
      } finally {
        button.disabled = false;
      }
    }
    dialog.showModal();
  });
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register(new URL("sw.js", root), {scope: root.href, updateViaCache:"none"})
      .catch(() => console.warn("Kuroshio offline page unavailable"));
  }
})();
