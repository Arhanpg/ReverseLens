export async function listArticles() {
  const response = await fetch("/api/articles");
  if (!response.ok) throw new Error("Article request failed");
  return response.json();
}

export async function login(username, password) {
  return fetch("/api/users/login", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
}
