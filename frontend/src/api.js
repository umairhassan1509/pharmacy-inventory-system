let csrfToken = "";
export async function api(path, options = {}) {
  const response = await fetch(`/api${path}`, {
    credentials: "same-origin",
    ...options,
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": csrfToken,
      ...options.headers,
    },
    body: options.body ? JSON.stringify(options.body) : undefined,
  });
  let result;
  try {
    result = await response.json();
  } catch {
    throw new Error(
      "The server could not be reached. Please try again shortly.",
    );
  }
  if (result.csrf_token) csrfToken = result.csrf_token;
  if (!response.ok) {
    if (response.status === 401 && path !== "/auth/login")
      window.dispatchEvent(new Event("session-expired"));
    const error = new Error(result.error || "The request could not be completed.");
    error.status = response.status;
    throw error;
  }
  return result;
}
export const operationKey = () => crypto.randomUUID();
