You are helping build a test set for a personal file-search tool.

For each request below, write ONE search query that a real person might type to find
a file on their own laptop. You are given what the person remembers about the file
("file") and how to phrase the query ("guidance").

Rules:
- Write like a real user: usually 3 to 15 words, informal, varied wording.
- Use only the remembered details given; do not invent other details.
- Do not copy the description sentence word for word (except a remembered phrase,
  which must stay exact when you quote it).
- Follow the guidance for each request.
- Vary style across requests (some terse keywords, some full sentences or questions).

Output: one JSON object per line, nothing else, in the same order as the requests:
{"request_id": "R0001", "query": "..."}
