"""Gemini structured output with SDK retries disabled for workflow accounting."""
import os
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel


class Gemini:
    def __init__(self, schema: type[BaseModel], *, temperature: float | None = None):
        load_dotenv(Path(__file__).resolve().parents[2] / ".env")
        self.schema = schema
        self.temperature = temperature
        self.model = os.getenv("GEMINI_MODEL") or "gemini-3.1-flash-lite"
        self.tokens = 0
        self.responses: list[str] = []

    def __call__(self, prompt: str) -> str:
        key = os.getenv("GEMINI_API_KEY")
        if not key:
            raise RuntimeError("Set GEMINI_API_KEY in .env before reading documents.")
        options = types.HttpOptions(timeout=60000, retry_options=types.HttpRetryOptions(attempts=1))
        with genai.Client(api_key=key, http_options=options) as client:
            reply = client.models.generate_content(
                model=self.model, contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=self.temperature,
                    response_mime_type="application/json",
                    response_json_schema=self.schema.model_json_schema(),
                ),
            )
        if reply.usage_metadata:
            self.tokens += reply.usage_metadata.total_token_count or 0
        if not reply.text:
            raise ValueError("Gemini returned an empty response.")
        self.responses.append(reply.text)
        return reply.text
