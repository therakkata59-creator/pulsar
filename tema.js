// Escrito por Matías Hernán
try { const t = localStorage.getItem("pulsar-theme");
  if (t === "light" || t === "dark") document.documentElement.dataset.theme = t;
  if (localStorage.getItem("pulsar-guia-uso") === "vista") document.documentElement.classList.add("guia-vista");
} catch (e) {}
