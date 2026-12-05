const syncMeta = () => {
  const dark = document.documentElement.dataset.theme === "dark";
  document
    .getElementById("meta-theme-color")
    .setAttribute("content", dark ? "#0b0b0d" : "#f5f5f3");
};

syncMeta();

document.getElementById("theme-btn").addEventListener("click", () => {
  const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = next;
  try {
    localStorage.setItem("motherland-theme", next);
  } catch {}
  syncMeta();
});

const pw = document.getElementById("pw");
const peek = document.getElementById("peek");
peek.addEventListener("click", () => {
  const showing = pw.type === "text";
  pw.type = showing ? "password" : "text";
  peek.setAttribute("aria-label", showing ? "Show password" : "Hide password");
  pw.focus();
});
