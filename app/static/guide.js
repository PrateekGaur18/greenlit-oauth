for (const b of document.querySelectorAll("[data-copy]")) b.addEventListener("click", async () => {
  const text = b.dataset.copy === "link" ? location.origin + location.pathname : document.getElementById(b.dataset.copy).innerText;
  const was = b.textContent;
  try { await navigator.clipboard.writeText(text); b.textContent = "Copied"; }
  catch { b.textContent = "Couldn't copy"; }
  setTimeout(() => { b.textContent = was; }, 1600);
});

// A link to a step or a source may point inside a folded section: open the fold, then go there.
function reveal() {
  const t = location.hash && document.getElementById(decodeURIComponent(location.hash.slice(1)));
  if (!t) return;
  let folded = false;
  for (let d = t.closest("details"); d; d = d.parentElement.closest("details")) { folded = true; d.open = true; }
  if (folded) requestAnimationFrame(() => t.scrollIntoView());
}
addEventListener("hashchange", reveal);
for (const a of document.querySelectorAll('a[href^="#"]')) a.addEventListener("click", () => setTimeout(reveal, 0));
reveal();
