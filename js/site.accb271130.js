// Small enhancements for stanislavkazanov.com.
// The page is complete without JavaScript; everything here only adds to it.
(() => {
  "use strict";

  // YouTube: nothing is loaded from YouTube until the visitor presses play.
  // Modifier clicks keep the normal link behaviour (open on youtube.com).
  document.querySelectorAll("a[data-yt]").forEach((link) => {
    link.addEventListener("click", (event) => {
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button) return;
      event.preventDefault();
      const frame = document.createElement("iframe");
      // The player gets only what it needs: no navigation of this page, no forms or downloads.
      // Popups (the "Watch on YouTube" link) open as normal, unsandboxed tabs. Set before src.
      frame.sandbox.add(
        "allow-scripts",
        "allow-same-origin",
        "allow-presentation",
        "allow-popups",
        "allow-popups-to-escape-sandbox",
      );
      frame.src = "https://www.youtube-nocookie.com/embed/" + encodeURIComponent(link.dataset.yt) + "?autoplay=1&rel=0";
      frame.title = link.dataset.title || "Video";
      frame.allow = "autoplay; encrypted-media; picture-in-picture; fullscreen";
      frame.referrerPolicy = "strict-origin-when-cross-origin";
      if (link.parentElement) link.parentElement.dataset.playing = "";
      link.replaceWith(frame);
      frame.focus();
    });
  });

  // Copy buttons. They stay hidden where the Clipboard API is missing.
  // data-copy holds the text itself; data-copy-from names the element whose text is copied.
  const status = document.getElementById("copy-status");
  const announce = (message) => {
    if (status) status.textContent = message;
  };
  if (navigator.clipboard) {
    document.querySelectorAll("button[data-copy], button[data-copy-from]").forEach((button) => {
      const label = button.textContent;
      let timer;
      button.hidden = false;
      button.addEventListener("click", () => {
        let text = button.dataset.copy || "";
        if (button.dataset.copyFrom) {
          const source = document.getElementById(button.dataset.copyFrom);
          text = source ? source.textContent.replace(/\s+/g, " ").trim() : "";
        }
        if (!text) return;
        navigator.clipboard.writeText(text).then(
          () => {
            clearTimeout(timer);
            button.textContent = "Copied";
            announce("Copied to clipboard");
            timer = setTimeout(() => {
              button.textContent = label;
              announce("");
            }, 2000);
          },
          () => announce("Could not copy. Select the text instead."),
        );
      });
    });
  }

  // Highlight the section in view. The sections come from the page itself; a
  // section without its own menu item names the item it belongs to in data-nav.
  const links = Array.from(document.querySelectorAll(".nav a[href^='#']"));
  if (links.length && "IntersectionObserver" in window) {
    const observer = new IntersectionObserver(
      (entries) => {
        const entry = entries.find((item) => item.isIntersecting);
        if (!entry) return;
        const hash = "#" + (entry.target.dataset.nav || entry.target.id);
        links.forEach((link) => {
          if (link.getAttribute("href") === hash) link.setAttribute("aria-current", "location");
          else link.removeAttribute("aria-current");
        });
      },
      { rootMargin: "-40% 0px -55% 0px" },
    );
    document.querySelectorAll("main > [id]").forEach((section) => observer.observe(section));
  }

  // Press kit: a link to #press opens it, so it can be sent to journalists.
  const kit = document.getElementById("press");
  if (kit) {
    const openKit = () => {
      if (window.location.hash === "#press") kit.open = true;
    };
    openKit();
    window.addEventListener("hashchange", openKit);
    document.querySelectorAll("a[href='#press']").forEach((link) => {
      link.addEventListener("click", () => {
        kit.open = true;
      });
    });
  }

  // Printing: expand collapsed blocks for the printout, then restore them.
  let expanded = [];
  window.addEventListener("beforeprint", () => {
    expanded = Array.from(document.querySelectorAll("details:not([open])"));
    expanded.forEach((details) => {
      details.open = true;
    });
  });
  window.addEventListener("afterprint", () => {
    expanded.forEach((details) => {
      details.open = false;
    });
    expanded = [];
  });
})();
