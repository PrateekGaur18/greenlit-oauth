for (const b of document.querySelectorAll("[data-copy]")) b.addEventListener("click", async () => {
  const text = b.dataset.copy === "link" ? location.origin + location.pathname : document.getElementById(b.dataset.copy).innerText;
  const was = b.textContent;
  try { await navigator.clipboard.writeText(text); b.textContent = "Copied"; }
  catch { b.textContent = "Couldn't copy"; }
  setTimeout(() => { b.textContent = was; }, 1600);
});
