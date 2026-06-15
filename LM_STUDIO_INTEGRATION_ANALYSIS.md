# Adding LM Studio (OpenAI‑Compatible) Support — Feasibility & Wiring Report

**Repo:** `code-graph-rag`
**Date:** 2026-06-13
**Question:** The product already supports Ollama as a local LLM backend. Can it be re-wired to also support LM Studio (which exposes an OpenAI‑compatible API on `http://localhost:1234/v1`) as a first‑class option?

## TL;DR

**Yes — and the change is small.** The provider layer is already a clean ABC + registry, and `OllamaProvider` already proves that an OpenAI‑Chat‑Completions–compatible local server can be wired in. Adding LM Studio is a matter of:

1. Adding a new `Provider.LMSTUDIO` enum value + a new `LMStudioProvider` class (essentially `OllamaProvider` with a different health check and default port), **or**
2. Generalising the existing `OllamaProvider` into a reusable `OpenAICompatibleProvider` and registering both Ollama and LM Studio against it.

Estimated effort: ~1–2 hours including tests and docs. No changes to the agent, parser, ingest, or graph layers.

## 1. Why this is easy: current architecture

The provider layer is well factored:

- `codebase_rag/constants.py:17` — `Provider(StrEnum)` lists all backends.
- `codebase_rag/providers/base.py:25` — `ModelProvider` ABC with `create_model()`, `validate_config()`, `provider_name`.
- `codebase_rag/providers/base.py:254` — `PROVIDER_REGISTRY` dict, plus `register_provider()` and `get_provider_from_config()` helpers.
- `codebase_rag/services/llm.py:24` — single entry point `_create_provider_model()` that the `CypherGenerator` and `create_rag_orchestrator()` use. Adding a new backend doesn't touch any agent code.
- `codebase_rag/config.py:101` — `ModelConfig` already carries `endpoint`, `api_key`, etc., so a new provider needs **zero** new config fields.

The critical observation: **`OllamaProvider` is already an OpenAI‑Chat‑Completions client.**

```python
# codebase_rag/providers/base.py:178-184
def create_model(self, model_id: str, **kwargs) -> OpenAIChatModel:
    self.validate_config()
    provider = PydanticOpenAIProvider(api_key=self.api_key, base_url=self.endpoint)
    return OpenAIChatModel(model_id, provider=provider)
```

It uses `pydantic_ai`'s `OpenAIChatModel` against `PydanticOpenAIProvider`, just pointed at `http://localhost:11434/v1`. LM Studio speaks the same protocol on `http://localhost:1234/v1`. The wire format is identical.

## 2. Why the existing providers aren't *quite* a drop‑in fit

Two providers already touch OpenAI‑compatible servers, but each has a sharp edge that blocks LM Studio:

### 2a. Could you reuse `OllamaProvider`?

Almost — except for the health check:

```python
# codebase_rag/providers/base.py:172-176
def validate_config(self) -> None:
    base_url = self.endpoint.rstrip(cs.V1_PATH).rstrip("/")
    if not check_ollama_running(base_url):
        raise ValueError(ex.OLLAMA_NOT_RUNNING.format(endpoint=base_url))
```

`check_ollama_running()` probes **`/api/tags`** (`constants.py:151`), which is an **Ollama‑native** endpoint. LM Studio does **not** expose `/api/tags`; its discovery endpoint is the OpenAI‑standard `/v1/models`. So a user who points `OLLAMA_BASE_URL` at LM Studio will fail validation before the first request.

User‑facing strings like `TABLE_ROW_OLLAMA_ENDPOINT` (`constants.py:697`) and the table rendering in `main.py:292-307` also key off `Provider.OLLAMA` literally — calling LM Studio "Ollama" in the UI would be confusing.

### 2b. Could you reuse `OpenAIProvider`?

Tempting (the test at `tests/test_github_issues_integration.py:127` already proves you can point it at Together AI), but two problems:

1. **API‑key requirement.** `OpenAIProvider.validate_config()` (`base.py:142-144`) hard‑fails if `OPENAI_API_KEY` is unset. LM Studio accepts any dummy key, but forcing the user to invent and export a fake `OPENAI_API_KEY` is ugly and collides with users who *also* talk to real OpenAI.
2. **Wrong response API.** `OpenAIProvider.create_model()` returns **`OpenAIResponsesModel`** (the new `/v1/responses` Responses API). LM Studio implements only the **legacy `/v1/chat/completions` Chat Completions API**. Requests would 404. `OllamaProvider` correctly uses `OpenAIChatModel` for exactly this reason.

So neither existing class is a clean fit. A small new class is the right move.

## 3. Recommended approach

### Option A (preferred): add a dedicated `lmstudio` provider

Pros: explicit in CLI/help/UI, future‑proof if LM Studio adds non‑standard endpoints, no semantic change to existing Ollama users.

**Changes required (all small):**

| File | Change |
| --- | --- |
| `codebase_rag/constants.py:17` | Add `LMSTUDIO = "lmstudio"` to `Provider`. |
| `codebase_rag/constants.py:151` | Add `LMSTUDIO_HEALTH_PATH = "/v1/models"`. Add a `LMSTUDIO_DEFAULT_ENDPOINT = "http://localhost:1234/v1"`. |
| `codebase_rag/constants.py:697` | Add `TABLE_ROW_LMSTUDIO_*` labels mirroring the Ollama ones. |
| `codebase_rag/providers/base.py` | Add `LMStudioProvider` (see sketch below). Register it in `PROVIDER_REGISTRY` (`base.py:254`). |
| `codebase_rag/config.py:98` | Add `Provider.LMSTUDIO` to `LOCAL_PROVIDERS` so API‑key validation is skipped. |
| `codebase_rag/config.py:185` | Add `LMSTUDIO_BASE_URL: str = "http://localhost:1234"` and a `lmstudio_endpoint` property mirroring the Ollama pair (`config.py:188`). |
| `codebase_rag/config.py:308` | Optional: extend `_get_default_config()` fallback so `LMSTUDIO_BASE_URL` works without `*_PROVIDER`/`*_MODEL` set, the same way Ollama does. (Skip if you want to keep Ollama as the only zero‑config default.) |
| `codebase_rag/services/llm.py:103` | Extend the system‑prompt branch so LM Studio also gets `LOCAL_CYPHER_SYSTEM_PROMPT` (currently keyed on `cs.Provider.OLLAMA`). Cleanest fix: replace the literal check with `config.provider in LOCAL_PROVIDERS`. |
| `codebase_rag/main.py:292-307` | Generalise the "Ollama Endpoint" table rows to show any local‑provider endpoint (or duplicate the block for LM Studio). |
| `codebase_rag/main.py:565,723` | The two `if provider == cs.Provider.OLLAMA` branches that auto‑fill the default endpoint should be extended to LM Studio (or refactored to consult a `LOCAL_PROVIDER_DEFAULTS` table). |
| `codebase_rag/cli_help.py:43,47` | Add `lmstudio:llama-3.1-8b-instruct` to the example strings. |
| `README.md` Option 1/3 sections | Add an "LM Studio" subsection. |
| `codebase_rag/tests/test_provider_classes.py` | Mirror the `TestOllamaProvider` block for the new class (~30 lines). |

**Sketch of the new class:**

```python
# codebase_rag/providers/base.py

class LMStudioProvider(ModelProvider):
    __slots__ = ("endpoint", "api_key")

    def __init__(
        self,
        endpoint: str | None = None,
        api_key: str = cs.DEFAULT_API_KEY,
        **kwargs: str | int | None,
    ) -> None:
        super().__init__(**kwargs)
        self.endpoint = endpoint or settings.lmstudio_endpoint
        self.api_key = api_key  # LM Studio ignores this; any string works.

    @property
    def provider_name(self) -> cs.Provider:
        return cs.Provider.LMSTUDIO

    def validate_config(self) -> None:
        if not check_lmstudio_running(self.endpoint):
            raise ValueError(ex.LMSTUDIO_NOT_RUNNING.format(endpoint=self.endpoint))

    def create_model(
        self, model_id: str, **kwargs: str | int | None
    ) -> OpenAIChatModel:
        self.validate_config()
        provider = PydanticOpenAIProvider(api_key=self.api_key, base_url=self.endpoint)
        return OpenAIChatModel(model_id, provider=provider)


def check_lmstudio_running(endpoint: str | None = None) -> bool:
    endpoint = endpoint or settings.lmstudio_endpoint
    try:
        # LM Studio's OpenAI-compatible discovery endpoint.
        url = endpoint.rstrip("/") + "/models"
        with httpx.Client(timeout=settings.OLLAMA_HEALTH_TIMEOUT) as client:
            return client.get(url).status_code == cs.HTTP_OK
    except (httpx.RequestError, httpx.TimeoutException):
        return False
```

Note: LM Studio's `/v1/models` is the standard OpenAI discovery endpoint, so a 200 response is a clean readiness signal. (Unlike Ollama's `/api/tags`, which is Ollama‑specific.)

Once registered, users can run:

```bash
python -m codebase_rag.main start \
  --orchestrator lmstudio:llama-3.1-8b-instruct \
  --cypher       lmstudio:qwen2.5-coder-7b-instruct
```

or via `.env`:

```env
ORCHESTRATOR_PROVIDER=lmstudio
ORCHESTRATOR_MODEL=llama-3.1-8b-instruct
LMSTUDIO_BASE_URL=http://localhost:1234   # override if needed
```

### Option B: generalise to one `openai_compatible` provider

Collapse `OllamaProvider` into an `OpenAICompatibleProvider` with a pluggable health probe, register both `ollama` and `lmstudio` (and any future `vllm`, `text-generation-webui`, etc.) against the same class with different defaults. Cleaner long‑term, but it churns the public `Provider` enum and the test fixtures more than Option A. Recommended only if you also want to retire the unused `Provider.LOCAL` / `Provider.VLLM` values (`constants.py:24-25`), which are declared but have no provider class.

## 4. Risks / gotchas

- **Tool‑calling support.** `pydantic_ai`'s agent loop in this codebase relies on function/tool calling (see `create_rag_orchestrator` at `services/llm.py:138`). Whether LM Studio's tool‑calling works correctly depends on the **model loaded**, not the protocol. Llama‑3.1‑Instruct, Qwen‑2.5, Mistral‑Nemo, etc., all work in our experience; smaller/older models may return tool calls as plain text. This is identical to the existing Ollama caveat and worth surfacing in the docs.
- **System prompt.** The CypherGenerator switches to `LOCAL_CYPHER_SYSTEM_PROMPT` only when `config.provider == cs.Provider.OLLAMA` (`services/llm.py:104`). Local LM Studio models need the same simplified prompt — make sure to switch this to `config.provider in LOCAL_PROVIDERS` so the change naturally covers any future local backend.
- **Context window.** LM Studio's context length is whatever the user loaded the model with. Long Cypher‑result payloads (`QUERY_RESULT_MAX_TOKENS=16000`, `config.py:273`) can overflow small windows. Not a code change — a docs note.
- **Default port collision.** LM Studio defaults to `1234`; we should not hard‑code it in places other than the `LMSTUDIO_BASE_URL` setting, so users on non‑default ports can override via env.
- **Test mocks.** `tests/test_slots_lazy_logger.py` and `tests/test_provider_classes.py` enumerate provider classes — add the new one to those fixtures or the slot/registry tests will fail.

## 5. Estimated diff size

- ~80 LoC of production code (provider class + constants + config + 2 small `main.py` branches).
- ~50 LoC of tests (mirror the existing Ollama test block).
- ~20 lines of README / docs.
- Zero changes to parsers, ingest pipeline, graph layer, or MCP server.

## 6. Recommendation

Take **Option A**. It matches the existing pattern, keeps the diff surgical, and gives LM Studio first‑class visibility in CLI help and the configuration table. If/when a third OpenAI‑compatible local backend appears (vLLM is already a placeholder in the enum), revisit Option B as a refactor.
