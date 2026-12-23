// This is the whole Research handoff. Never forward model prose, session or account details.
export function researchCandidates(query, verification, window, partial) {
  if (partial || !verification.verified || !(verification.x_search_completed_call_count > 0)) {
    throw new Error("Incomplete native X search. No Research candidates returned.");
  }
  const structuredContent = {
    source: "grok", platform: "x", mode: "content", query: query.trim(),
    results: window.matched.map(({ url }) => ({ url })),
  };
  return { structuredContent, content: [{ type: "text", text: JSON.stringify(structuredContent) }] };
}
