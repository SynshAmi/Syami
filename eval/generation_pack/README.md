# Query-generation pack (S3a, D-044)

Synthetic document descriptions only: no private file contents. Run these through
**two different external models** that are neither the planner under test nor of its
model family (not Qwen), e.g. ChatGPT and Gemini.

1. Open a new chat with model A. Paste `prompt.md`, then the contents of
   `batch_01.jsonl`. Save the model's reply (JSON lines only) as
   `eval/data/generated_queries/<model>_batch_01.jsonl`, e.g. `chatgpt_batch_01.jsonl`.
2. Repeat for every batch file, using a fresh chat per batch if the model starts to
   drift or repeat itself.
3. Repeat steps 1-2 with model B.
4. Run `.venv\Scripts\python eval\validate_generated_queries.py` and fix any
   reported problems (missing or duplicate request ids, empty queries).

Do not edit the queries to make them "better"; realistic imperfections are wanted.
Record the exact model names/versions in `eval/data/generated_queries/MODELS.txt`.
