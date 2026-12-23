// Small enhancements for stanislavkazanov.com.
// The page is complete without JavaScript; everything here only adds to it.
(() => {
  "use strict";

  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

  // YouTube: nothing is loaded from YouTube until the visitor presses play.
  // Modifier clicks keep the normal link behaviour (open on youtube.com).
  document.querySelectorAll("a[data-yt]").forEach((link) => {
    link.addEventListener("click", (event) => {
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button) return;
      event.preventDefault();
      const frame = document.createElement("iframe");
      // The player gets only what it needs: no navigation of this page, no forms or downloads.
      // Popups (the "Watch on YouTube" link) open as normal, unsandboxed tabs. Set before src.
      frame.sandbox.add("allow-scripts", "allow-same-origin", "allow-presentation", "allow-popups", "allow-popups-to-escape-sandbox");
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
          () => announce("Could not copy. Select the text instead.")
        );
      });
    });
  }

  // Section navigation.
  const nav = document.querySelector(".topbar nav");
  const list = nav && nav.querySelector(".nav");
  const links = list ? Array.from(list.querySelectorAll("a[href^='#']")) : [];

  // On narrow screens the bar scrolls sideways. The fade at the edge is shown
  // only when the items really do not fit, so a fitting bar never looks cut off.
  const fitNav = () => {
    if (!nav || !list) return;
    const padding = parseFloat(getComputedStyle(list).paddingRight) || 0;
    nav.toggleAttribute("data-overflow", list.scrollWidth - padding > nav.clientWidth + 1);
  };
  if (nav && list) {
    // ResizeObserver also fires once right after the first layout, so there is
    // no synchronous measurement (and no forced reflow) while the page loads.
    if ("ResizeObserver" in window) new ResizeObserver(fitNav).observe(nav);
    else {
      fitNav();
      window.addEventListener("resize", fitNav);
    }
    if (document.fonts) document.fonts.ready.then(fitNav);
  }

  // Highlight the section in view. The sections come from the page itself; a
  // section without its own menu item names the item it belongs to in data-nav.
  if (links.length && "IntersectionObserver" in window) {
    const byId = new Map(links.map((link) => [link.getAttribute("href").slice(1), link]));
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (!entry.isIntersecting) return;
          const id = entry.target.dataset.nav || entry.target.id;
          links.forEach((link) => link.removeAttribute("aria-current"));
          const current = byId.get(id);
          if (!current) return;
          current.setAttribute("aria-current", "location");
          if (nav.hasAttribute("data-overflow")) {
            nav.scrollTo({
              left: Math.max(0, current.offsetLeft - 16),
              behavior: reducedMotion.matches ? "auto" : "smooth",
            });
          }
        });
      },
      { rootMargin: "-40% 0px -55% 0px" }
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
