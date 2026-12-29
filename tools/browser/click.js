// Clicks Download once on each page that `make download` opens. Pages you open yourself are left alone.
// It never touches the check for a person: it waits until you're through.
const MARK = "rom-queue"; // tools/vimm.py puts this after the # in the address.

if (location.hash === `#${MARK}`) {
  sessionStorage.setItem(MARK, location.pathname); // The check reloads the page without the #. This lasts as long as the tab.
  history.replaceState(null, "", location.pathname); // So that reloading the page later doesn't download it again.
}

if (sessionStorage.getItem(MARK) === location.pathname) {
  if (document.getElementById("turnstile-form")) {
    document.title = "👉 Are you human? Click here";
  } else {
    let looks = 0;
    const timer = setInterval(() => {
      const button = document.querySelector("#dl-form button[type=submit]:enabled");
      if (!button && ++looks < 10) return;
      clearInterval(timer);
      sessionStorage.removeItem(MARK);
      document.title = button ? "⬇ Download clicked" : "⚠ No Download button here";
      button?.click();
    }, 1000);
  }
}
