import { listArticles } from "./api.js";

export const applicationName = "Conduit Mini";
export async function renderHome(root = document.querySelector("#app")) {
  const articles = await listArticles();
  root.innerHTML = articles.map((article) => `<article><h2>${article.title}</h2></article>`).join("");
}

// Execute the fixture application as a browser would.
await renderHome();
