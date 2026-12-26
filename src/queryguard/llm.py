import argparse
import json
import os
from dataclasses import dataclass
from time import perf_counter
from typing import Literal, Protocol

import httpx
from dotenv import load_dotenv
from google import genai
from google.genai import errors, types
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from queryguard.config import ENV_FILE
from queryguard.prompts import MAX_SQL_LENGTH, PROMPT_VERSION, SYSTEM_PROMPT
from queryguard.schema import BusinessSchema

RetryReason = Literal["sql_syntax", "unknown_column", "undefined_relation", "type_mismatch"]


class SQLDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)

    sql: str = Field(max_length=MAX_SQL_LENGTH)
    intent: str = Field(min_length=1, max_length=600)
    tables: list[str] = Field(max_length=12)
    assumptions: list[str] = Field(max_length=8)
    clarification_required: bool

    @model_validator(mode="after")
    def check_response(self):
        if self.clarification_required == bool(self.sql):
            raise ValueError("Return SQL or request clarification.")
        if any(len(value) > 240 for value in self.assumptions):
            raise ValueError("An assumption is too long.")
        if len(set(self.tables)) != len(self.tables) or any(
            len(table) > 63 for table in self.tables
        ):
            raise ValueError("Invalid table list.")
        if self.clarification_required and self.tables:
            raise ValueError("A clarification must use an empty table list.")
        return self


@dataclass(frozen=True)
class Generation:
    draft: SQLDraft
    provider: str
    model: str
    duration_ms: float
    total_tokens: int | None = None
    prompt_version: str = PROMPT_VERSION


class ProviderError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class Provider(Protocol):
    def generate(
        self, question: str, schema: BusinessSchema, retry: RetryReason | None = None
    ) -> Generation: ...


def gemini_client() -> genai.Client:
    load_dotenv(ENV_FILE)
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        raise ProviderError("provider_configuration", "Set GEMINI_API_KEY to use Gemini.")
    return genai.Client(
        api_key=key,
        http_options=types.HttpOptions(
            timeout=15000, retry_options=types.HttpRetryOptions(attempts=1)
        ),
    )


def explain_provider_error(exc: Exception) -> ProviderError:
    code = getattr(exc, "code", None)
    if code == 429:
        return ProviderError(
            "provider_quota", "Gemini quota was reached. Check project rate limits."
        )
    if code in (400, 401, 403, 404):
        return ProviderError(
            "provider_configuration", "Check the Gemini API key and the configured model."
        )
    return ProviderError("provider_unavailable", "Gemini is temporarily unavailable.")


class GeminiProvider:
    def __init__(self):
        self.client = gemini_client()
        self.model = os.getenv("GEMINI_MODEL", "").strip()
        if not self.model:
            self.client.close()
            raise ProviderError("provider_configuration", "Set GEMINI_MODEL to an available model.")

    def generate(
        self, question: str, schema: BusinessSchema, retry: RetryReason | None = None
    ) -> Generation:
        started = perf_counter()
        contents = json.dumps(
            {
                "schema": schema.prompt_context(),
                "question": question,
                "prior_error_category": retry,
            },
            ensure_ascii=False,
        )
        try:
            response = self.client.models.generate_content(
                model=self.model,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_PROMPT,
                    response_mime_type="application/json",
                    response_json_schema=SQLDraft.model_json_schema(),
                    max_output_tokens=4096,
                ),
            )
        except (errors.APIError, httpx.RequestError, OSError) as exc:
            raise explain_provider_error(exc) from None

        try:
            draft = SQLDraft.model_validate_json(response.text or "")
            if set(draft.tables) - schema.names:
                raise ValueError("Invalid table in model metadata")
        except (ValidationError, ValueError):
            raise ProviderError(
                "invalid_provider_response", "Gemini returned an invalid SQL draft."
            ) from None
        usage = response.usage_metadata
        return Generation(
            draft,
            "gemini",
            self.model,
            (perf_counter() - started) * 1000,
            usage.total_token_count if usage else None,
        )

    def close(self) -> None:
        self.client.close()


NET_LINES = """
WITH net_lines AS (
    SELECT o.id AS order_id, o.branch_id, o.ordered_on,
           i.product_id,
           round(i.quantity * i.unit_price * (1 - i.discount_rate), 2)
           - round(COALESCE(r.quantity, 0) * i.unit_price * (1 - i.discount_rate), 2) AS revenue,
           (i.quantity - COALESCE(r.quantity, 0)) * i.unit_cost AS retained_cost
    FROM retail.orders o
    JOIN retail.order_items i ON i.order_id = o.id
    LEFT JOIN retail.returns r ON r.order_item_id = i.id
        AND r.returned_on <= CAST('2025-12-31' AS DATE)
    WHERE o.status = 'completed' AND o.ordered_on <= CAST('2025-12-31' AS DATE)
)
"""

MOCK_ANSWERS = {
    "which region generated the highest revenue": (
        "Find the region with the highest net merchandise revenue.",
        ["orders", "order_items", "returns", "branches", "regions"],
        NET_LINES
        + """
        SELECT r.name AS region, SUM(n.revenue) AS revenue
        FROM net_lines n JOIN retail.branches b ON b.id = n.branch_id
        JOIN retail.regions r ON r.id = b.region_id
        GROUP BY r.id, r.name ORDER BY revenue DESC, r.name LIMIT 1
        """,
    ),
    "what were the top five products by profit": (
        "Rank five products by gross profit.",
        ["orders", "order_items", "returns", "products"],
        NET_LINES
        + """
        SELECT p.name AS product, SUM(n.revenue - n.retained_cost) AS gross_profit
        FROM net_lines n JOIN retail.products p ON p.id = n.product_id
        GROUP BY p.id, p.name ORDER BY gross_profit DESC, p.name LIMIT 5
        """,
    ),
    "compare monthly sales during the last quarter": (
        "Compare net merchandise revenue by month in the previous full calendar quarter.",
        ["orders", "order_items", "returns"],
        NET_LINES
        + """
        SELECT DATE_TRUNC('month', ordered_on) AS month, SUM(revenue) AS revenue
        FROM net_lines
        WHERE ordered_on >= CAST('2025-07-01' AS DATE)
          AND ordered_on < CAST('2025-10-01' AS DATE)
        GROUP BY DATE_TRUNC('month', ordered_on) ORDER BY month
        """,
    ),
    "which customers placed more than five orders": (
        "Find synthetic customers with more than five completed orders.",
        ["orders"],
        """
        SELECT customer_id, COUNT(*) AS order_count FROM retail.orders
        WHERE status = 'completed' GROUP BY customer_id HAVING COUNT(*) > 5
        ORDER BY order_count DESC, customer_id
        """,
    ),
    "what percentage of orders were returned": (
        "Measure the percentage of completed orders that had a return.",
        ["orders", "order_items", "returns"],
        """
        SELECT ROUND(100.0 * COUNT(DISTINCT CASE WHEN r.order_item_id IS NOT NULL THEN o.id END)
                     / NULLIF(COUNT(DISTINCT o.id), 0), 2) AS return_rate_percent
        FROM retail.orders o JOIN retail.order_items i ON i.order_id = o.id
        LEFT JOIN retail.returns r ON r.order_item_id = i.id
            AND r.returned_on <= CAST('2025-12-31' AS DATE)
        WHERE o.status = 'completed'
        """,
    ),
    "rank branches by revenue within each region": (
        "Rank branches by net merchandise revenue within their region.",
        ["orders", "order_items", "returns", "branches", "regions"],
        NET_LINES
        + """
        SELECT r.name AS region, b.name AS branch, SUM(n.revenue) AS revenue,
               DENSE_RANK() OVER (PARTITION BY r.id ORDER BY SUM(n.revenue) DESC) AS regional_rank
        FROM net_lines n JOIN retail.branches b ON b.id = n.branch_id
        JOIN retail.regions r ON r.id = b.region_id
        GROUP BY r.id, r.name, b.id, b.name ORDER BY region, regional_rank, branch
        """,
    ),
}


class MockProvider:
    def generate(
        self, question: str, schema: BusinessSchema, retry: RetryReason | None = None
    ) -> Generation:
        started = perf_counter()
        normalized = " ".join(question.casefold().split()).rstrip("?.")
        answer = MOCK_ANSWERS.get(normalized)
        if answer and set(answer[1]) <= schema.names:
            intent, tables, statement = answer
            draft = SQLDraft(
                sql=statement,
                intent=intent,
                tables=tables,
                assumptions=[],
                clarification_required=False,
            )
        else:
            clarification = (
                "Which periods should I compare for declining category sales?"
                if normalized == "which categories had declining sales"
                else "The offline mock only covers the documented sample questions."
            )
            draft = SQLDraft(
                sql="",
                intent=clarification,
                tables=[],
                assumptions=[],
                clarification_required=True,
            )
        return Generation(draft, "mock", "retail-fixtures-1", (perf_counter() - started) * 1000)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="List Gemini models accessible to your API project."
    )
    parser.parse_args()
    try:
        with gemini_client() as client:
            for model in client.models.list():
                if "generateContent" in (model.supported_actions or []):
                    print(model.name)
    except ProviderError as exc:
        parser.exit(1, f"{exc}\n")
    except (errors.APIError, httpx.RequestError, OSError) as exc:
        parser.exit(1, f"{explain_provider_error(exc)}\n")
    print("Check active project quotas at https://aistudio.google.com/rate-limit")


if __name__ == "__main__":
    main()
